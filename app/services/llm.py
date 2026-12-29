from openai import AsyncOpenAI

from app.config import Settings

from pydantic import BaseModel

def create_client(settings: Settings) -> AsyncOpenAI:
    return AsyncOpenAI(
        api_key=settings.api_key,
        base_url="https://openrouter.ai/api/v1",
        timeout=30.0,
        max_retries=2,
    )


async def ask_llm(client: AsyncOpenAI, model: str, prompt: str) -> str:
    response = await client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=20,
        temperature=0,
    )
    content = response.choices[0].message.content if response.choices else None
    if not content:
        raise RuntimeError("The model returned an empty response")
    return content.strip()

async def ask_structured(
    client: AsyncOpenAI, model: str, system: str, user: str,
    schema: type[BaseModel],
):
    response = await client.with_options(timeout=60.0).chat.completions.parse(
        model=model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        response_format=schema,
        max_tokens=4000,
        temperature=0,
        extra_body={"provider": {"require_parameters": True}},
    )
    parsed = response.choices[0].message.parsed if response.choices else None
    if parsed is None:
        raise RuntimeError("The model returned no structured result")
    return parsed