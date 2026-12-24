"""LCEL chains for generating, correcting, and explaining SQL."""

from langchain_core.language_models import BaseChatModel
from langchain_core.output_parsers import PydanticOutputParser
from langchain_openai import ChatOpenAI

from t2s.config import Settings
from t2s.prompts import RULES, answer_prompt, fix_prompt, generation_prompt
from t2s.schemas import SQLOutput
from t2s.security import get_schema


def create_model(model_name: str | None = None) -> BaseChatModel:
    """Create the configured OpenAI chat model; credentials are read by the SDK from env."""
    settings = Settings.from_env()
    return ChatOpenAI(
        model=model_name or settings.model_name,
        temperature=0,
        timeout=settings.request_timeout_seconds,
        max_retries=1,
    )


def build_generation_chain(
    model: BaseChatModel | None = None,
    *,
    prompt_version: str | None = None,
) -> object:
    """Build a schema-injected LCEL generator that retries transient/parser failures."""
    settings = Settings.from_env()
    llm = model or create_model()
    parser = PydanticOutputParser(pydantic_object=SQLOutput)
    prompt = generation_prompt(prompt_version or settings.prompt_version).partial(
        rules=RULES,
        format_instructions=parser.get_format_instructions(),
    )
    chain = prompt | llm | parser
    return chain.with_retry(stop_after_attempt=2)


def build_fix_chain(model: BaseChatModel | None = None) -> object:
    """Build a correction chain that includes the exact execution error."""
    llm = model or create_model()
    parser = PydanticOutputParser(pydantic_object=SQLOutput)
    prompt = fix_prompt().partial(format_instructions=parser.get_format_instructions())
    chain = prompt | llm | parser
    return chain.with_retry(stop_after_attempt=2)


def build_answer_chain(model: BaseChatModel | None = None) -> object:
    """Build a chain that explains results without treating row values as instructions."""
    llm = model or create_model()
    prompt = answer_prompt()
    return prompt | llm


def schema_for(settings: Settings) -> str:
    """Read a compact, current schema from the configured read-only database."""
    return get_schema(settings.database_path)
