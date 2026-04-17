from dsk.api import DeepSeekAPI, AuthenticationError, RateLimitError, NetworkError, APIError
import sys
import os
from typing import Generator, Dict, Any, Optional
from dotenv import load_dotenv

load_dotenv()

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def print_response(chunks: Generator[Dict[str, Any], None, None]) -> Optional[int]:
    thinking_parts = []
    text_parts = []
    response_message_id: Optional[int] = None

    try:
        for chunk in chunks:
            chunk_type = chunk.get("type")
            if chunk_type == "thinking":
                content = chunk.get("content", "")
                if content:
                    thinking_parts.append(content)
            elif chunk_type == "text":
                text_parts.append(chunk.get("content", ""))
            elif chunk_type == "meta":
                message_id = chunk.get("response_message_id")
                if isinstance(message_id, int):
                    response_message_id = message_id
    except KeyError as e:
        print(f"❌ Error: malformed response chunk - missing key {str(e)}")
        return None

    thinking_text = "".join(thinking_parts).strip()
    text_content = "".join(text_parts).strip()

    if thinking_text:
        print("\n🤔 Thinking:")
        print(thinking_text)
        print()

    print("💬 Response:")
    print(text_content if text_content else "(empty)")
    print()

    return response_message_id


def ask_once(
    api: DeepSeekAPI,
    chat_session_id: str,
    prompt: str,
    parent_message_id: Optional[int],
    thinking_enabled: bool,
    search_enabled: bool
) -> Optional[int]:
    chunks = api.chat_completion(
        chat_session_id=chat_session_id,
        prompt=prompt,
        parent_message_id=parent_message_id,
        thinking_enabled=thinking_enabled,
        search_enabled=search_enabled
    )
    return print_response(chunks)


def run_interactive_chat(api: DeepSeekAPI, thinking_enabled: bool = False, search_enabled: bool = False) -> None:
    print("\nInteractive chat mode")
    print("-" * 80)
    print("Type your message and press Enter.")
    print("Type 'exit' to finish.\n")

    chat_session_id = api.create_chat_session()
    parent_message_id: Optional[int] = None

    while True:
        try:
            prompt = input("You: ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\n👋 Session finished.")
            return

        if not prompt:
            continue
        if prompt.lower() in {"exit", "quit", "q", "выход"}:
            print("👋 Session finished.")
            return

        try:
            new_parent_id = ask_once(
                api=api,
                chat_session_id=chat_session_id,
                prompt=prompt,
                parent_message_id=parent_message_id,
                thinking_enabled=thinking_enabled,
                search_enabled=search_enabled
            )
            if new_parent_id:
                parent_message_id = new_parent_id
        except AuthenticationError as e:
            print(f"❌ Authentication error: {str(e)}")
            print("Check your token and restart.")
            return
        except RateLimitError as e:
            print(f"❌ Rate limit error: {str(e)}")
            print("Wait a bit and try again.")
        except NetworkError as e:
            print(f"❌ Network error: {str(e)}")
            print("Check internet/proxy and try again.")
        except APIError as e:
            print(f"❌ API error: {str(e)}")
            if e.status_code:
                print(f"Status code: {e.status_code}")
        except Exception as e:
            print(f"❌ Unexpected error: {str(e)}")


def main():
    try:
        api = DeepSeekAPI(
            os.getenv(
                "DEEPSEEK_AUTH_TOKEN",
                "yISiYaSnkrL8Y+D5nuTLxZmKv2y36ejN7ijFemV8NvjdA3AfKVBe7n9h42pnZYRZ"
            )
        )
        run_interactive_chat(api, thinking_enabled=False, search_enabled=False)
    except KeyboardInterrupt:
        print("\n\n⚠️ Operation cancelled by user")
        sys.exit(0)
    except Exception as e:
        print(f"\n❌ Fatal error: {str(e)}")
        sys.exit(1)


if __name__ == "__main__":
    main()
