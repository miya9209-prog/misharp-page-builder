"""OpenAI 호출 공통부. 구조화 출력(JSON 스키마)으로 받아 파싱 실패를 없앤다.

오류는 LLMError(한국어 원인 + 해결 방법)로 바꿔 던진다. API 키는 로그·화면에 남기지 않는다.
"""
from __future__ import annotations

import base64
import io
import json
import logging
import time
from typing import Any, Dict, List, Optional

log = logging.getLogger("page_builder")

# 2026-11-30 실제 비교: gpt-5(reasoning_effort=low) 원고 약 40초·품질 최상, gpt-4.1 약 20초·양호,
# gpt-4o 약 25초·사실 오류(실착 메모 왜곡)와 근거 없는 주장 반복. → gpt-5 기본.
DEFAULT_MODEL = "gpt-5"


class LLMError(Exception):
    """사용자에게 그대로 보여줄 수 있는 한국어 메시지를 가진 오류."""


def make_client(api_key: str):
    from openai import OpenAI

    return OpenAI(api_key=api_key, timeout=180)


def _supports_temperature(model: str) -> bool:
    # gpt-5 / o 시리즈 추론 모델은 temperature 조정을 받지 않는다.
    return not (model.startswith("gpt-5") or model.startswith("o"))


def _friendly(exc: Exception) -> LLMError:
    import openai

    log.error("OpenAI 호출 실패: %s", type(exc).__name__, exc_info=exc)
    if isinstance(exc, openai.AuthenticationError):
        return LLMError("OpenAI 키가 올바르지 않습니다. Streamlit 앱 Settings → Secrets의 OPENAI_API_KEY 값을 확인해 주세요.")
    if isinstance(exc, openai.PermissionDeniedError):
        return LLMError("이 OpenAI 키로는 선택한 모델을 쓸 수 없습니다. Secrets의 OPENAI_MODEL을 지우거나(gpt-4o 사용) 키 권한을 확인해 주세요.")
    if isinstance(exc, openai.NotFoundError):
        return LLMError("설정한 OpenAI 모델 이름을 찾을 수 없습니다. Secrets의 OPENAI_MODEL 값을 확인하거나 지워 주세요.")
    if isinstance(exc, openai.RateLimitError):
        if "quota" in str(exc).lower():
            return LLMError("OpenAI 사용 한도(크레딧)가 부족합니다. platform.openai.com의 Billing에서 잔액·한도를 확인해 주세요.")
        return LLMError("OpenAI 요청이 잠시 몰렸습니다. 1분쯤 뒤에 다시 눌러 주세요.")
    if isinstance(exc, (openai.APIConnectionError, openai.APITimeoutError)):
        return LLMError("OpenAI 서버에 연결하지 못했습니다(네트워크 또는 시간 초과). 잠시 후 다시 시도해 주세요. 사진이 많으면 장수를 줄여 주세요.")
    if isinstance(exc, openai.BadRequestError):
        return LLMError("OpenAI가 요청을 거절했습니다. 사진 파일이 너무 크거나 형식이 맞지 않을 수 있습니다. 사진을 줄이거나 빼고 다시 시도해 주세요.")
    return LLMError(f"AI 응답 처리 중 문제가 생겼습니다({type(exc).__name__}). 다시 시도해도 같으면 관리자에게 logs 내용을 전달해 주세요.")


def call_json(
    client,
    *,
    model: str,
    system: str,
    user_text: str,
    schema: Dict[str, Any],
    schema_name: str,
    images: Optional[List[str]] = None,
    temperature: float = 0.4,
    effort: str = "low",
    retries: int = 2,
) -> Dict[str, Any]:
    """구조화 출력으로 JSON 객체 하나를 받는다. images는 data URL 목록."""
    import openai

    content: Any = user_text
    if images:
        content = [{"type": "text", "text": user_text}] + [
            {"type": "image_url", "image_url": {"url": url, "detail": "high"}} for url in images
        ]
    kwargs: Dict[str, Any] = dict(
        model=model,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": content}],
        response_format={
            "type": "json_schema",
            "json_schema": {"name": schema_name, "strict": True, "schema": schema},
        },
    )
    if _supports_temperature(model):
        kwargs["temperature"] = temperature
    elif model.startswith("gpt-5"):
        # 기본(medium)은 원고 1건에 2분 이상 걸려 실무에 느리다. 생각 시간을 줄인다.
        kwargs["reasoning_effort"] = effort

    last_exc: Optional[Exception] = None
    for attempt in range(retries + 1):
        try:
            resp = client.chat.completions.create(**kwargs)
            message = resp.choices[0].message
            if getattr(message, "refusal", None):
                raise LLMError("AI가 이 요청에 답하지 않았습니다. 입력 내용을 확인하고 다시 시도해 주세요.")
            return json.loads(message.content)
        except LLMError:
            raise
        except (openai.AuthenticationError, openai.PermissionDeniedError, openai.NotFoundError, openai.BadRequestError) as exc:
            raise _friendly(exc) from exc
        except openai.RateLimitError as exc:
            last_exc = exc
            if "quota" in str(exc).lower():
                break
            time.sleep(3 * (attempt + 1))
        except Exception as exc:  # 연결 오류, JSON 손상 등
            last_exc = exc
            time.sleep(1.5 * (attempt + 1))
    raise _friendly(last_exc or RuntimeError("unknown"))


# ─────────────────────────────────────────────
# 사진 준비: 긴 변 1280px JPEG로 줄여 비용·시간을 아낀다.
# ─────────────────────────────────────────────
def image_to_data_url(data: bytes, max_side: int = 1280) -> str:
    from PIL import Image, ImageOps

    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((max_side, max_side))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode("ascii")
