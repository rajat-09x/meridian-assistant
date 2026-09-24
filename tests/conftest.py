import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.llm.mock import MockLLMProvider
from app.main import create_app


@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None)


@pytest.fixture
def llm() -> MockLLMProvider:
    return MockLLMProvider()


@pytest.fixture
def client(settings: Settings, llm: MockLLMProvider):
    with TestClient(create_app(settings, llm=llm)) as c:
        yield c
