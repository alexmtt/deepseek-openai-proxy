import json
import os
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional, Union

from dotenv import load_dotenv
from fastapi import FastAPI, Header
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from dsk.api import APIError, AuthenticationError, DeepSeekAPI, NetworkError, RateLimitError

load_dotenv(dotenv_path=Path(__file__).resolve().parent / ".env", override=True)

app = FastAPI(title="DeepSeek OpenAI Proxy", version="1.0.0")

_clients_by_token: Dict[str, DeepSeekAPI] = {}
_token_rotation_index = 0


def _env_flag(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


class ChatMessage(BaseModel):
    role: str
    content: Optional[Union[str, List[Dict[str, Any]]]] = ""
    name: Optional[str] = None


class ChatCompletionRequest(BaseModel):
    model: Optional[str] = None
    messages: List[ChatMessage]
    stream: bool = False
    temperature: Optional[float] = None
    max_tokens: Optional[int] = None
    user: Optional[str] = None


def _error_response(status: int, message: str, error_type: str, code: Optional[str] = None) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={
            "error": {
                "message": message,
                "type": error_type,
                "param": None,
                "code": code,
            }
        },
    )


def _require_proxy_auth(authorization: Optional[str]) -> Optional[JSONResponse]:
    if _env_flag("OPENAI_PROXY_NO_AUTH", default=False):
        return None

    expected_key = os.getenv("OPENAI_PROXY_API_KEY", "local-dev-key")
    if not expected_key:
        return None

    if not authorization or not authorization.startswith("Bearer "):
        return _error_response(401, "Missing Bearer token", "invalid_request_error", "invalid_api_key")

    received_key = authorization.split(" ", 1)[1].strip()
    if received_key != expected_key:
        return _error_response(401, "Invalid API key", "invalid_request_error", "invalid_api_key")

    return None


def _extract_text(content: Optional[Union[str, List[Dict[str, Any]]]]) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: List[str] = []
        for item in content:
            if not isinstance(item, dict):
                continue
            if item.get("type") != "text":
                continue
            text = item.get("text", "")
            if isinstance(text, str):
                parts.append(text)
        return "".join(parts)
    return str(content)


def _build_prompt(messages: List[ChatMessage]) -> str:
    lines: List[str] = []
    for message in messages:
        content = _extract_text(message.content).strip()
        if not content:
            continue
        role = (message.role or "user").upper()
        lines.append(f"{role}: {content}")
    return "\n\n".join(lines).strip()


def _parse_tokens(raw_tokens: str) -> List[str]:
    normalized = raw_tokens.replace("\n", ",").replace(";", ",")
    return [part.strip() for part in normalized.split(",") if part.strip()]


def _get_clients_in_rotation() -> List[DeepSeekAPI]:
    global _token_rotation_index

    single_token = os.getenv("DEEPSEEK_AUTH_TOKEN", "").strip()
    multi_tokens = _parse_tokens(os.getenv("DEEPSEEK_AUTH_TOKENS", ""))

    token_candidates: List[str] = []
    if single_token:
        token_candidates.append(single_token)
    token_candidates.extend(multi_tokens)

    tokens: List[str] = []
    seen = set()
    for token in token_candidates:
        if token in seen:
            continue
        seen.add(token)
        tokens.append(token)

    if not tokens:
        raise RuntimeError("DEEPSEEK_AUTH_TOKEN or DEEPSEEK_AUTH_TOKENS is not set")

    for cached_token in list(_clients_by_token.keys()):
        if cached_token not in seen:
            del _clients_by_token[cached_token]

    start_index = _token_rotation_index % len(tokens)
    _token_rotation_index = (start_index + 1) % len(tokens)
    ordered_tokens = tokens[start_index:] + tokens[:start_index]

    clients: List[DeepSeekAPI] = []
    for token in ordered_tokens:
        client = _clients_by_token.get(token)
        if client is None:
            client = DeepSeekAPI(token)
            _clients_by_token[token] = client
        clients.append(client)
    return clients


def _stream_chunks(request: ChatCompletionRequest, model_name: str) -> Generator[str, None, None]:
    completion_id = f"chatcmpl-{uuid.uuid4().hex}"
    created = int(time.time())
    prompt = _build_prompt(request.messages)
    thinking_enabled = _env_flag("OPENAI_PROXY_THINKING", default=False)
    search_enabled = _env_flag("OPENAI_PROXY_SEARCH", default=False)

    start_payload = {
        "id": completion_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": model_name,
        "choices": [{"index": 0, "delta": {"role": "assistant"}, "finish_reason": None}],
    }

    selected_api: Optional[DeepSeekAPI] = None
    chat_session_id: Optional[str] = None
    setup_error: Optional[Exception] = None
    try:
        for api in _get_clients_in_rotation():
            try:
                chat_session_id = api.create_chat_session()
                selected_api = api
                break
            except (AuthenticationError, RateLimitError, NetworkError, APIError) as error:
                setup_error = error
                continue
    except RuntimeError as error:
        setup_error = error

    yield f"data: {json.dumps(start_payload, ensure_ascii=False)}\n\n"

    try:
        if selected_api is None or chat_session_id is None:
            message = str(setup_error) if setup_error else "No available token/client"
            raise RuntimeError(message)

        chunks = selected_api.chat_completion(
            chat_session_id=chat_session_id,
            prompt=prompt,
            parent_message_id=None,
            thinking_enabled=thinking_enabled,
            search_enabled=search_enabled,
        )

        for chunk in chunks:
            if chunk.get("type") != "text":
                continue
            content = chunk.get("content", "")
            if not content:
                continue
            payload = {
                "id": completion_id,
                "object": "chat.completion.chunk",
                "created": created,
                "model": model_name,
                "choices": [{"index": 0, "delta": {"content": content}, "finish_reason": None}],
            }
            yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
    except (RuntimeError, AuthenticationError, RateLimitError, NetworkError, APIError) as e:
        error_payload = {
            "id": completion_id,
            "object": "chat.completion.chunk",
            "created": created,
            "model": model_name,
            "choices": [
                {
                    "index": 0,
                    "delta": {"content": f"\n[proxy-error] {str(e)}"},
                    "finish_reason": None,
                }
            ],
        }
        yield f"data: {json.dumps(error_payload, ensure_ascii=False)}\n\n"
    except Exception as e:
        error_payload = {
            "id": completion_id,
            "object": "chat.completion.chunk",
            "created": created,
            "model": model_name,
            "choices": [
                {
                    "index": 0,
                    "delta": {"content": f"\n[proxy-error] Unexpected streaming error: {str(e)}"},
                    "finish_reason": None,
                }
            ],
        }
        yield f"data: {json.dumps(error_payload, ensure_ascii=False)}\n\n"

    finish_payload = {
        "id": completion_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": model_name,
        "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
    }
    yield f"data: {json.dumps(finish_payload, ensure_ascii=False)}\n\n"
    yield "data: [DONE]\n\n"


def _collect_completion(request: ChatCompletionRequest) -> str:
    prompt = _build_prompt(request.messages)
    thinking_enabled = _env_flag("OPENAI_PROXY_THINKING", default=False)
    search_enabled = _env_flag("OPENAI_PROXY_SEARCH", default=False)

    last_error: Optional[Exception] = None
    for api in _get_clients_in_rotation():
        try:
            chat_session_id = api.create_chat_session()
            text_parts: List[str] = []

            for chunk in api.chat_completion(
                chat_session_id=chat_session_id,
                prompt=prompt,
                parent_message_id=None,
                thinking_enabled=thinking_enabled,
                search_enabled=search_enabled,
            ):
                if chunk.get("type") == "text":
                    text_parts.append(chunk.get("content", ""))

            return "".join(text_parts).strip()
        except (AuthenticationError, RateLimitError, NetworkError, APIError) as error:
            last_error = error
            continue

    if last_error:
        raise last_error
    raise RuntimeError("No available token/client")


@app.get("/health")
def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.get("/v1/models")
def list_models(authorization: Optional[str] = Header(default=None)) -> JSONResponse:
    auth_error = _require_proxy_auth(authorization)
    if auth_error:
        return auth_error

    model_name = os.getenv("OPENAI_PROXY_MODEL", "dsk-chat")
    return JSONResponse(
        content={
            "object": "list",
            "data": [
                {
                    "id": model_name,
                    "object": "model",
                    "created": int(time.time()),
                    "owned_by": "deepseek-proxy",
                }
            ],
        }
    )


@app.post("/v1/chat/completions")
def chat_completions(
    request: ChatCompletionRequest,
    authorization: Optional[str] = Header(default=None),
):
    auth_error = _require_proxy_auth(authorization)
    if auth_error:
        return auth_error

    if not request.messages:
        return _error_response(400, "messages must not be empty", "invalid_request_error", "bad_request")

    model_name = request.model or os.getenv("OPENAI_PROXY_MODEL", "dsk-chat")

    try:
        if request.stream:
            return StreamingResponse(
                _stream_chunks(request, model_name),
                media_type="text/event-stream",
                headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
            )

        content = _collect_completion(request)
        response_id = f"chatcmpl-{uuid.uuid4().hex}"
        created = int(time.time())
        return JSONResponse(
            content={
                "id": response_id,
                "object": "chat.completion",
                "created": created,
                "model": model_name,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": content},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            }
        )
    except RuntimeError as e:
        return _error_response(500, str(e), "server_error", "configuration_error")
    except AuthenticationError as e:
        return _error_response(401, str(e), "authentication_error", "invalid_auth")
    except RateLimitError as e:
        return _error_response(429, str(e), "rate_limit_error", "rate_limit")
    except NetworkError as e:
        return _error_response(503, str(e), "api_connection_error", "network_error")
    except APIError as e:
        status_code = e.status_code if e.status_code else 500
        return _error_response(status_code, str(e), "api_error", "upstream_api_error")
    except Exception as e:
        return _error_response(500, f"Unexpected proxy error: {str(e)}", "server_error", "unexpected_error")
