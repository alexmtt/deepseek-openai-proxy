from curl_cffi import requests
from typing import Optional, Dict, Any, Generator, Literal, List, Union, Tuple
import json
import os
from .pow import DeepSeekPOW

try:
    import requests as std_requests
except ImportError:
    std_requests = None

ThinkingMode = Literal['detailed', 'simple', 'disabled']
SearchMode = Literal['enabled', 'disabled']

class DeepSeekError(Exception):
    """Base exception for all DeepSeek API errors"""
    pass

class AuthenticationError(DeepSeekError):
    """Raised when authentication fails"""
    pass

class RateLimitError(DeepSeekError):
    """Raised when API rate limit is exceeded"""
    pass

class NetworkError(DeepSeekError):
    """Raised when network communication fails"""
    pass

class APIError(DeepSeekError):
    """Raised when API returns an error response"""
    def __init__(self, message: str, status_code: Optional[int] = None):
        super().__init__(message)
        self.status_code = status_code

class DeepSeekAPI:
    BASE_URL = "https://chat.deepseek.com/api/v0"
    
    def __init__(self, auth_token: str):
        if not auth_token or not isinstance(auth_token, str):
            raise AuthenticationError("Invalid auth token provided")

        normalized_token = auth_token.strip()
        if normalized_token.lower().startswith("bearer "):
            normalized_token = normalized_token[7:].strip()
        normalized_token = normalized_token.strip().strip('"').strip("'").strip()

        if not normalized_token:
            raise AuthenticationError("Invalid auth token provided")

        self.auth_token = normalized_token
        self.pow_solver = DeepSeekPOW()
        self.impersonate_profile = os.getenv("DSK_IMPERSONATE", "chrome120")
        self.disable_impersonate = os.getenv("DSK_DISABLE_IMPERSONATE", "").lower() in {
            "1", "true", "yes", "on"
        }
        
    def _get_headers(self, pow_response: Optional[str] = None) -> Dict[str, str]:
        headers = {
            'accept': '*/*',
            'accept-language': 'en,fr-FR;q=0.9,fr;q=0.8,es-ES;q=0.7,es;q=0.6,en-US;q=0.5,am;q=0.4,de;q=0.3',
            'authorization': f'Bearer {self.auth_token}',
            'content-type': 'application/json',
            'origin': 'https://chat.deepseek.com',
            'referer': 'https://chat.deepseek.com/',
            'user-agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36',
            'x-app-version': '20241129.1',
            'x-client-locale': 'en_US',
            'x-client-platform': 'web',
            'x-client-version': '1.0.0-always',
        }
        
        if pow_response:
            headers['x-ds-pow-response'] = pow_response
            
        return headers

    def _curl_request(self,
                     method: str,
                     url: str,
                     headers: Dict[str, str],
                     json_data: Dict[str, Any],
                     stream: bool = False,
                     impersonate: Optional[str] = None) -> Any:
        kwargs = {
            'method': method,
            'url': url,
            'headers': headers,
            'json': json_data,
            'stream': stream,
            'timeout': None,
        }
        if impersonate:
            kwargs['impersonate'] = impersonate
        return requests.request(**kwargs)

    def _stdlib_request(self,
                        method: str,
                        url: str,
                        headers: Dict[str, str],
                        json_data: Dict[str, Any],
                        stream: bool = False) -> Any:
        if std_requests is None:
            raise NetworkError("`requests` package is not installed for fallback network backend")

        return std_requests.request(
            method=method,
            url=url,
            headers=headers,
            json=json_data,
            stream=stream,
            timeout=None
        )

    def _request_with_fallback(self,
                               method: str,
                               url: str,
                               headers: Dict[str, str],
                               json_data: Dict[str, Any],
                               stream: bool = False) -> Any:
        errors: List[str] = []

        if not self.disable_impersonate and self.impersonate_profile:
            try:
                return self._curl_request(
                    method, url, headers, json_data, stream=stream, impersonate=self.impersonate_profile
                )
            except requests.exceptions.RequestException as e:
                errors.append(f"curl+impersonate failed: {str(e)}")

        try:
            return self._curl_request(method, url, headers, json_data, stream=stream)
        except requests.exceptions.RequestException as e:
            errors.append(f"curl failed: {str(e)}")

        if std_requests is not None:
            try:
                return self._stdlib_request(method, url, headers, json_data, stream=stream)
            except std_requests.exceptions.RequestException as e:
                errors.append(f"requests failed: {str(e)}")

        raise NetworkError("All network attempts failed. " + " | ".join(errors))

    def _payload_preview(self, payload: Any, max_chars: int = 320) -> str:
        try:
            text = json.dumps(payload, ensure_ascii=False)
        except Exception:
            text = str(payload)
        if len(text) > max_chars:
            return text[:max_chars] + "..."
        return text

    def _raise_payload_error(self, payload: Any, status_code: Optional[int] = None) -> None:
        if not isinstance(payload, dict):
            return

        code = payload.get("code")
        success = payload.get("success")
        error_value = payload.get("error")
        has_error = code not in (None, 0, "0") or success is False or error_value not in (None, "", False)
        if not has_error:
            return

        message_value = (
            payload.get("msg")
            or payload.get("message")
            or payload.get("error_msg")
            or error_value
            or "Unknown API error"
        )
        message = message_value if isinstance(message_value, str) else self._payload_preview(message_value)
        details = f"(code={code}) {message}" if code not in (None, "", 0, "0") else message
        normalized = details.lower()

        if any(part in normalized for part in ("auth", "token", "unauthorized", "forbidden", "expired")):
            raise AuthenticationError(f"Authentication failed: {details}")
        if "rate" in normalized or "too many" in normalized or str(code) == "429":
            raise RateLimitError(f"API rate limit exceeded: {details}")

        raise APIError(f"API error: {details}", status_code)

    def _extract_chat_session_id(self, response: Any) -> Optional[str]:
        if not isinstance(response, dict):
            return None

        candidates = [
            response.get("data", {}).get("biz_data", {}).get("id"),
            response.get("data", {}).get("id"),
            response.get("biz_data", {}).get("id"),
            response.get("data", {}).get("biz_data", {}).get("chat_session_id"),
            response.get("data", {}).get("chat_session_id"),
            response.get("chat_session_id"),
            response.get("id"),
        ]
        for value in candidates:
            if isinstance(value, (str, int)):
                return str(value)
        return None
        
    def _make_request(self, method: str, endpoint: str, json_data: Dict[str, Any], pow_required: bool = False) -> Any:
        url = f"{self.BASE_URL}{endpoint}"
        
        try:
            headers = self._get_headers()
            if pow_required:
                challenge = self._get_pow_challenge()
                pow_response = self.pow_solver.solve_challenge(challenge)
                headers = self._get_headers(pow_response)
                
            response = self._request_with_fallback(method, url, headers, json_data)
            
            if response.status_code == 401:
                raise AuthenticationError("Invalid or expired authentication token")
            elif response.status_code == 429:
                raise RateLimitError("API rate limit exceeded. Please wait before making more requests")
            elif response.status_code >= 500:
                raise APIError(f"Server error occurred: {response.text}", response.status_code)
            elif response.status_code != 200:
                raise APIError(f"API request failed: {response.text}", response.status_code)

            payload = response.json()
            self._raise_payload_error(payload, response.status_code)
            return payload
            
        except json.JSONDecodeError:
            raise APIError("Invalid JSON response from server")
        
    def _get_pow_challenge(self) -> Dict[str, Any]:
        try:
            response = self._make_request(
                'POST',
                '/chat/create_pow_challenge',
                {'target_path': '/api/v0/chat/completion'}
            )
            return response['data']['biz_data']['challenge']
        except KeyError:
            raise APIError("Invalid challenge response format from server")

    def create_chat_session(self) -> str:
        """Creates a new chat session and returns the session ID"""
        attempts = [
            ({'character_id': None}, False),
            ({'character_id': None}, True),
            ({}, False),
            ({}, True),
        ]
        last_response: Any = None

        for payload, pow_required in attempts:
            response = self._make_request(
                'POST',
                '/chat_session/create',
                payload,
                pow_required=pow_required,
            )
            session_id = self._extract_chat_session_id(response)
            if session_id:
                return session_id
            last_response = response

        preview = self._payload_preview(last_response)
        raise APIError(f"Invalid session creation response format from server: {preview}")

    def chat_completion(self, 
                       chat_session_id: str,
                       prompt: str,
                       parent_message_id: Optional[int] = None,
                       thinking_enabled: bool = True,
                       search_enabled: bool = False) -> Generator[Dict[str, Any], None, None]:
        """
        Send a message and get streaming response
        
        Args:
            chat_session_id (str): The ID of the chat session
            prompt (str): The message to send
            parent_message_id (Optional[int]): ID of the parent message for threading
            thinking_enabled (bool): Whether to show the thinking process
            search_enabled (bool): Whether to enable web search for up-to-date information
                
        Returns:
            Generator[Dict[str, Any], None, None]: Yields message chunks with content and type
            
        Raises:
            AuthenticationError: If the authentication token is invalid
            RateLimitError: If the API rate limit is exceeded
            NetworkError: If a network error occurs
            APIError: If any other API error occurs
        """
        if not prompt or not isinstance(prompt, str):
            raise ValueError("Prompt must be a non-empty string")
        if not chat_session_id or not isinstance(chat_session_id, str):
            raise ValueError("Chat session ID must be a non-empty string")
            
        json_data = {
            'chat_session_id': chat_session_id,
            'parent_message_id': parent_message_id,
            'prompt': prompt,
            'ref_file_ids': [],
            'thinking_enabled': thinking_enabled,
            'search_enabled': search_enabled,
        }

        try:
            headers = self._get_headers(
                pow_response=self.pow_solver.solve_challenge(
                    self._get_pow_challenge()
                )
            )

            response = self._request_with_fallback(
                'POST',
                f"{self.BASE_URL}/chat/completion",
                headers,
                json_data,
                stream=True
            )
            
            if response.status_code != 200:
                error_text = next(response.iter_lines(), b'').decode('utf-8', 'ignore')
                if response.status_code == 401:
                    raise AuthenticationError("Invalid or expired authentication token")
                elif response.status_code == 429:
                    raise RateLimitError("API rate limit exceeded")
                else:
                    raise APIError(f"API request failed: {error_text}", response.status_code)
            
            patch_path: Optional[str] = None
            patch_op: Optional[str] = None
            for chunk in response.iter_lines():
                try:
                    parsed, patch_path, patch_op = self._parse_chunk(chunk, patch_path, patch_op)
                    if parsed:
                        yield parsed
                        if parsed.get('finish_reason') == 'stop':
                            break
                except Exception as e:
                    raise APIError(f"Error parsing response chunk: {str(e)}")
                    
        except NetworkError:
            raise
        except APIError:
            raise
        except Exception as e:
            raise NetworkError(f"Network error occurred during streaming: {str(e)}")

    def _parse_chunk(self,
                     chunk: Union[bytes, str],
                     patch_path: Optional[str] = None,
                     patch_op: Optional[str] = None
                     ) -> Tuple[Optional[Dict[str, Any]], Optional[str], Optional[str]]:
        """Parse a SSE chunk from the API response"""
        if not chunk:
            return None, patch_path, patch_op
        if isinstance(chunk, str):
            chunk = chunk.encode('utf-8')
        line = chunk.decode('utf-8', 'ignore')
            
        try:
            if line.startswith('event: '):
                event_name = line[7:].strip()
                if event_name in {'finish', 'close'}:
                    return {'content': '', 'type': 'event', 'finish_reason': 'stop'}, patch_path, patch_op
                return None, patch_path, patch_op

            if not line.startswith('data: '):
                return None, patch_path, patch_op

            data = json.loads(line[6:])

            if 'request_message_id' in data or 'response_message_id' in data:
                return {
                    'content': '',
                    'type': 'meta',
                    'request_message_id': data.get('request_message_id'),
                    'response_message_id': data.get('response_message_id'),
                    'finish_reason': None
                }, patch_path, patch_op

            if 'choices' in data and data['choices']:
                choice = data['choices'][0]
                if 'delta' in choice:
                    delta = choice['delta']
                    return {
                        'content': delta.get('content', ''),
                        'type': delta.get('type', ''),
                        'finish_reason': choice.get('finish_reason')
                    }, patch_path, patch_op

            path = data.get('p', patch_path)
            op = data.get('o', patch_op)
            value = data.get('v')

            if isinstance(value, dict):
                response_payload = value.get('response')
                if isinstance(response_payload, dict):
                    response_status = response_payload.get('status')
                    thinking_content = response_payload.get('thinking_content')
                    text_content = response_payload.get('content')
                    if thinking_content:
                        return {
                            'content': thinking_content,
                            'type': 'thinking',
                            'finish_reason': 'stop' if response_status == 'FINISHED' else None
                        }, path, op
                    if text_content:
                        return {
                            'content': text_content,
                            'type': 'text',
                            'finish_reason': 'stop' if response_status == 'FINISHED' else None
                        }, path, op

            if path == 'response/status' and value == 'FINISHED':
                return {'content': '', 'type': 'event', 'finish_reason': 'stop'}, path, op

            if path == 'response/content' and op == 'APPEND' and isinstance(value, str):
                return {'content': value, 'type': 'text', 'finish_reason': None}, path, op

            if path == 'response/thinking_content' and op == 'APPEND' and isinstance(value, str):
                return {'content': value, 'type': 'thinking', 'finish_reason': None}, path, op
        except json.JSONDecodeError:
            raise APIError("Invalid JSON in response chunk")
        except Exception as e:
            raise APIError(f"Error parsing chunk: {str(e)}")
        
        return None, path, op
