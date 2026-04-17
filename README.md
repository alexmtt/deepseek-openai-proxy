# DeepSeek → OpenAI Proxy

[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.8%2B-blue.svg)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.100%2B-green.svg)](https://fastapi.tiangolo.com/)

A lightweight proxy server that exposes DeepSeek's API through an OpenAI-compatible interface. This allows you to use DeepSeek's powerful language model with any tool that supports OpenAI's API format, including VS Code AI agents like Cline, Continue, and Roo Code.

## ✨ Features

- **OpenAI-Compatible API** - Drop-in replacement for OpenAI's chat completion endpoint
- **VS Code Agent Ready** - Works seamlessly with Cline, Continue, Roo Code, and other AI coding assistants
- **Multi-Token Rotation** - Use multiple DeepSeek tokens with automatic failover and round-robin distribution
- **Streaming Support** - Real-time token-by-token responses
- **Thinking Mode** - Enable DeepSeek's reasoning capabilities
- **Web Search Integration** - Allow the model to search the web for up-to-date information
- **Local Deployment** - Runs on your machine (127.0.0.1) for security
- **Windows EXE Build** - Standalone executable with auto-startup option
- **Docker Support** - Containerized deployment option

## 🚀 Quick Start

### Prerequisites

- Python 3.8 or higher
- A valid DeepSeek authentication token (obtain from [chat.deepseek.com](https://chat.deepseek.com))

### Installation

1. **Clone the repository**
   ```bash
   git clone https://github.com/yourusername/deepseek-openai-proxy.git
   cd deepseek-openai-proxy
   ```

2. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure environment**
   ```bash
   cp .env.example .env
   ```
   Edit `.env` and add your DeepSeek token:
   ```env
   DEEPSEEK_AUTH_TOKEN=your_token_here
   OPENAI_PROXY_API_KEY=your_local_api_key
   OPENAI_PROXY_MODEL=dsk-chat
   ```

4. **Run the proxy**
   ```bash
   python -m uvicorn openai_proxy:app --host 127.0.0.1 --port 8010
   ```

5. **Verify it's working**
   ```bash
   curl http://127.0.0.1:8010/health
   ```

## 🔧 Configuration

### Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `DEEPSEEK_AUTH_TOKEN` | Your DeepSeek authentication token | Required |
| `DEEPSEEK_AUTH_TOKENS` | Comma-separated list of multiple tokens (for rotation) | None |
| `OPENAI_PROXY_API_KEY` | API key for authenticating requests to the proxy | `local-dev-key` |
| `OPENAI_PROXY_MODEL` | Model name exposed by the proxy | `dsk-chat` |
| `OPENAI_PROXY_THINKING` | Enable DeepSeek's reasoning mode | `0` |
| `OPENAI_PROXY_SEARCH` | Enable web search capability | `0` |
| `OPENAI_PROXY_NO_AUTH` | Disable Bearer token authentication (debug only) | `0` |

### Multi-Token Rotation

To use multiple tokens with automatic failover:

```env
DEEPSEEK_AUTH_TOKENS=token1,token2,token3
```

The proxy will:
- Cycle through tokens in round-robin fashion for each new request
- Automatically try the next token if the current one fails
- Cache client sessions per token for efficiency

## 💻 Usage with VS Code Agents

### Cline / Continue / Roo Code Configuration

1. Open your AI agent settings
2. Configure a new OpenAI-compatible model with:
   - **Base URL**: `http://127.0.0.1:8010/v1`
   - **API Key**: The value you set for `OPENAI_PROXY_API_KEY`
   - **Model**: The value you set for `OPENAI_PROXY_MODEL` (default: `dsk-chat`)

3. Start using the agent! Example prompts:
   - "Create a `hello.py` file with a greeting function"
   - "Fix the bug in `main.py` and save the changes"
   - "Add error handling to this function"

### API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/health` | GET | Health check |
| `/v1/models` | GET | List available models |
| `/v1/chat/completions` | POST | OpenAI-compatible chat completion |

#### Example API Call

```bash
curl -X POST http://127.0.0.1:8010/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer your_local_api_key" \
  -d '{
    "model": "dsk-chat",
    "messages": [
      {"role": "user", "content": "Hello, how are you?"}
    ],
    "stream": false
  }'
```

## 🏗️ Building Standalone Executable (Windows)

The project includes PowerShell scripts to build a standalone Windows executable:

```powershell
powershell -ExecutionPolicy Bypass -File .\build_exe.ps1 -OneFile
```

The executable will be created at `dist\DeepSeekProxy.exe`

### Auto-Start on Windows Login

To have the proxy start automatically when you log into Windows:

```powershell
powershell -ExecutionPolicy Bypass -File .\install_startup.ps1
```

To remove auto-start:
- Delete `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\DeepSeekProxy_Start.bat`

## 🐳 Docker Deployment

```dockerfile
FROM python:3.10-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8010
CMD ["uvicorn", "openai_proxy:app", "--host", "0.0.0.0", "--port", "8010"]
```

Build and run:
```bash
docker build -t deepseek-proxy .
docker run -p 8010:8010 --env-file .env deepseek-proxy
```

## 📁 Project Structure

```
deepseek-openai-proxy/
├── openai_proxy.py      # Main FastAPI application
├── dsk/                 # DeepSeek API client library
│   ├── __init__.py
│   ├── api.py          # API client implementation
│   ├── pow.py          # Proof of work utilities
│   └── wasm/           # WebAssembly modules
├── example.py           # Usage examples
├── run_proxy.py         # Convenience launcher
├── requirements.txt     # Python dependencies
├── .env.example         # Environment template
├── build_exe.ps1        # Windows executable builder
├── install_startup.ps1  # Windows auto-start installer
└── README.md           # This file
```

## 🔍 Troubleshooting

### Common Errors

| Error | Solution |
|-------|----------|
| `DEEPSEEK_AUTH_TOKEN is not set` | Ensure your `.env` file contains `DEEPSEEK_AUTH_TOKEN=...` and restart the server |
| `Authentication failed (code=40003)` | Your token is invalid. Make sure it's the web auth token from chat.deepseek.com (not an OpenAI API key) |
| `Invalid session creation response format` | The upstream API format may have changed, or your token may be expired. Check the detailed error message and refresh your token |
| `Connection refused` | The proxy isn't running. Start it with the uvicorn command above |

### Debugging Tips

1. **Check if the proxy is running**:
   ```bash
   curl http://127.0.0.1:8010/health
   ```

2. **View server logs** - The console will show detailed request/response information

3. **Test with curl** before configuring VS Code to isolate issues

## 🤝 Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

1. Fork the repository
2. Create your feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add some amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## ⚠️ Disclaimer

This is an unofficial adapter for DeepSeek's API. The API format may change, requiring updates to the parsing logic. Use at your own risk. Always keep your authentication tokens secure and never commit them to version control.

## 🙏 Acknowledgments

- Built with [FastAPI](https://fastapi.tiangolo.com/)
- OpenAI API format compatibility
- VS Code AI agent ecosystem (Cline, Continue, Roo Code)

## 📞 Support

For issues, questions, or contributions, please open an issue on GitHub.