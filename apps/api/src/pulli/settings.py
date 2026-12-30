from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PULLI_", env_file=ROOT / ".env", extra="ignore")

    database_url: str = "postgresql+psycopg://pulli:pulli@127.0.0.1:5432/pulli"
    controls_dir: Path = ROOT / "controls"
    kolam_dir: Path = ROOT / "packages/kolam"
    results_dir: Path = ROOT / "benchmark/results"
    default_region: str = "us-east-1"

    model_host: Literal["ollama", "openai"] = "ollama"
    model: str = "qwen2.5-coder:7b"
    ollama_url: str = "http://127.0.0.1:11434"
    openai_url: str = ""
    openai_key: SecretStr = SecretStr("")

    sandbox_image: str = "pulli/sandbox:local"
    sandbox_seconds: int = Field(default=120, ge=10, le=600)
    runner_socket: Path | None = None

    news: bool = True
    github_token: SecretStr = SecretStr("")
    github_client: str = ""
    github_secret: SecretStr = SecretStr("")
    github_url: str = "https://github.com"
    github_api: str = "https://api.github.com"
    owners: str = ""
    proxies: int = Field(default=1, ge=0, le=5)
    public_url: str = "http://localhost:3000"

    emulator: Literal["aws", "localstack"] = "aws"
    emulator_image: str = "pulli/emulator:local"
    localstack_image: str = (
        "localstack/localstack:2026.12.2@sha256:349da56192e867d06d2abb12738922be402bbd2d547f96e352ea6520bd1a51e3"
    )
    localstack_token: SecretStr = SecretStr("")
    watches: int = Field(default=1, ge=1, le=4)
    look_seconds: int = Field(default=15, ge=5, le=300)

    worker_runs: int = Field(default=2, ge=1, le=16)
    runs_per_minute: int = Field(default=10, ge=1)

    @property
    def signs_in(self) -> bool:
        return bool(self.github_client and self.github_secret.get_secret_value())

    @property
    def public_host(self) -> str:
        return urlsplit(self.public_url).hostname or ""

    def owns_home(self, login: str) -> bool:
        return login.lower() in self.owners.lower().replace(",", " ").split()

    @property
    def psycopg_url(self) -> str:
        return self.database_url.replace("postgresql+psycopg://", "postgresql://", 1)
