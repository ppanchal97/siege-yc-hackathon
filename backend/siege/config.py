from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # API keys
    oauth_tokens: str = ""
    supermemory_api_key: str = ""

    # Agent config
    model: str = "claude-sonnet-4-6"

    # Browser config
    browser_count: int = 4
    base_debug_port: int = 9300

    # Screenshot config
    screenshot_interval: float = 1.0
    screenshot_quality: int = 50

    # Server config
    host: str = "0.0.0.0"
    port: int = 8001

    # Chrome DevTools MCP
    chrome_devtools_mcp_command: str = "node"
    chrome_devtools_mcp_script: str = "/Users/parikpanchal/.npm/_npx/15c61037b1978c83/node_modules/chrome-devtools-mcp/build/src/index.js"

    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()
