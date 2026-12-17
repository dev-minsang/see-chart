import os
import pytest

from chartlab.commentary import (
    build_input, verify, generate_commentary, select_targets, template_text, run_batch, input_hash, josa,
)


@pytest.fixture
def inp():
    return build_input(
        ticker="005930", name="삼성전자", trade_date="2026-12-15", regime="UP_TURN", prev_regime="RANGE",
        regime_since="2026-12-15",
        indicators=dict(close=71200, change_pct=3.42, ma20=68950.4, ma60=67010, ma120=66500, atr14=1510.2,
                        atr_pct=2.12, adx14=21.37, slope60=0.418, vol_ratio=2.31, dist_ma20_atr=1.49),
        tags=[{"tag": "VOL_SPIKE", "evidence": {"vol_ratio": 5.2}}],
        patterns=[{"pattern": "DOUBLE_BOTTOM", "status": "CONFIRMED", "start_date": "2026-09-01",
                   "end_date": "2026-11-20", "status_date": "2026-12-15",
                   "points": {"lines": {"neckline": 70100.0}, "evidence": {"vol_ratio": 2.31}, "metrics": {}}}],
    )


def test_input_rounding(inp):
    assert inp["지표"]["종가"] == 71200 and inp["지표"]["MA20"] == 68950
    assert inp["지표"]["등락률_pct"] == 3.4 and inp["국면"]["이전"] == "횡보"
    assert inp["패턴"][0]["넥라인"] == 70100


def test_good_text_passes(inp):
    out = {"title": "삼성전자, 횡보에서 상승 전환으로",
           "body": "삼성전자의 국면이 2026-12-15에 횡보에서 상승 전환으로 바뀌었습니다. "
                   "종가 71,200원이 MA20 68,950원과 60일 이동평균 67,010원 위에 있고, 거래량비는 2.3입니다. "
                   "같은 날 넥라인 70,100원을 넘으며 쌍바닥이 완성됐습니다."}
    assert verify(out, inp) == []


@pytest.mark.parametrize("bad,why", [
    ("종가 71,500원으로 올랐습니다. 거래량비는 2.3입니다.", "입력에 없는 숫자"),
    ("종가가 MA20보다 2,250원 높습니다. 거래량비는 2.3입니다.", "입력에 없는 숫자"),      # 계산한 숫자
    ("종가는 7만 1200원입니다. 거래량비는 2.3입니다.", "만·억"),
    ("상승 전환입니다. 앞으로 추가 상승이 예상됩니다.", "금지 표현"),
    ("상승 전환입니다.", "문장"),
    ("12월 16일에 상승 전환이 확정됐습니다. 거래량비는 2.3입니다.", "날짜"),
])
def test_bad_text_fails(inp, bad, why):
    errs = verify({"title": "삼성전자 상승 전환", "body": bad}, inp)
    assert any(why in e for e in errs), errs


def test_indicator_names_not_counted(inp):
    out = {"title": "삼성전자 상승 전환", "body": "MA20과 60일선, 120일 이동평균 위에 있습니다. ATR(14)는 1,510원입니다."}
    assert verify(out, inp) == []


def test_template_always_valid(inp):
    assert verify(template_text(inp), inp) == []
    assert template_text(inp)["title"] == "삼성전자, 횡보에서 상승 전환으로"


def test_josa():
    assert josa("횡보", "으로/로") == "횡보로" and josa("대세 상승", "으로/로") == "대세 상승으로"
    assert josa("삼성전자", "은/는") == "삼성전자는" and josa("현대차", "은/는") == "현대차는"


class FakeClient:
    model = "fake"

    def __init__(self, outs):
        self.outs, self.prompts = list(outs), []

    def generate(self, system, user):
        self.prompts.append(user)
        return self.outs.pop(0)


def test_retry_then_success(inp):
    bad = {"title": "삼성전자 상승 전환", "body": "종가 71,500원입니다. 거래량비는 2.3입니다."}
    good = {"title": "삼성전자 상승 전환", "body": "횡보에서 상승 전환으로 바뀌었습니다. 종가는 71,200원입니다."}
    c = FakeClient([bad, good])
    r = generate_commentary(inp, c)
    assert r.source == "llm" and r.attempts == 2
    assert "71,500" in c.prompts[1]  # 오류를 되돌려 줌


def test_fallback_after_max_attempts(inp):
    bad = {"title": "x", "body": "목표가 9만원입니다. 매수하세요."}
    r = generate_commentary(inp, FakeClient([bad] * 3))
    assert r.source == "template" and r.errors


def test_select_and_skip(inp):
    regimes = [{"ticker": "A", "regime": "RANGE", "prev_regime": "RANGE"},
               {"ticker": "B", "regime": "UP_TURN", "prev_regime": "RANGE"}]
    pats = [{"ticker": "C", "status": "CONFIRMED"}, {"ticker": "D", "status": "FORMING"}]
    assert select_targets(regimes, pats) == {"B", "C"}
    assert run_batch([inp], None, {input_hash(inp)}) == []


def test_make_client_selection(monkeypatch):
    from chartlab.commentary import ClaudeClient, FallbackClient, GeminiClient, make_client
    for k in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "LLM_PROVIDER", "GEMINI_MODEL", "OPENROUTER_API_KEY",
              "GROQ_API_KEY", "MISTRAL_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    assert make_client() is None
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    assert isinstance(make_client(), ClaudeClient)
    monkeypatch.setenv("GEMINI_API_KEY", "y")
    c = make_client()
    assert isinstance(c, FallbackClient) and [type(x) for x in c.clients] == [GeminiClient, GeminiClient, ClaudeClient]
    assert [x.model for x in c.clients[:2]] == ["gemini-4-hydrogen", "gemini-3.8-flash"]
    assert c.clients[-1].model == "claude-haiku-5-5" or os.getenv("LLM_CLAUDE_MODEL")
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    assert isinstance(make_client(), GeminiClient)


def test_fallback_on_quota(inp):
    from chartlab.commentary import FallbackClient, QuotaExceeded

    class Dead:
        model = "dead"

        def generate(self, s, u):
            raise QuotaExceeded("credit")

    good = {"title": "삼성전자 상승 전환", "body": "횡보에서 상승 전환으로 바뀌었습니다. 종가는 71,200원입니다."}
    r = generate_commentary(inp, FallbackClient([Dead(), FakeClient([good])]))
    assert r.source == "llm"


def test_claude_request_shape(monkeypatch):
    """SDK 호출 인자 확인(네트워크 없음)."""
    from types import SimpleNamespace
    from chartlab.commentary import ClaudeClient
    seen = {}

    def create(**kw):
        seen.update(kw)
        return SimpleNamespace(stop_reason="end_turn",
                               content=[SimpleNamespace(type="text", text='{"title":"t","body":"b"}')])

    fake = SimpleNamespace(messages=SimpleNamespace(create=create),
                           beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    c = ClaudeClient(model="claude-opus-5-5")
    c._client = fake
    assert c.generate("sys", "user") == {"title": "t", "body": "b"}
    assert seen["fallbacks"] == "default" and seen["output_config"]["effort"] == "medium"
    assert "temperature" not in seen
    seen.clear()
    c = ClaudeClient(model="claude-haiku-5-5")
    c._client = fake
    c.generate("sys", "user")
    assert "fallbacks" not in seen


def test_real_opus_outputs_pass(inp):
    """2026-12-16 실데이터 시험 호출에서 오탐이던 표현들."""
    inp["지표"]["기울기60_ATR배"] = -1.97
    body = ("국면이 횡보에서 상승 전환으로 바뀌었습니다. 종가 71,200원은 MA60(60일 이동평균) 67,010원 위에 있고, "
            "기울기60_ATR배(60일 추세 기울기를 평균 변동폭으로 나눈 값)가 -1.97입니다. 이격도20 1.5 ATR배 수준입니다.")
    assert verify({"title": "삼성전자 상승 전환", "body": body}, inp) == []


def test_period_words_do_not_hide_fake_counts(inp):
    errs = verify({"title": "삼성전자 상승 전환", "body": "상승 전환입니다. 37일 연속 올랐습니다."}, inp)
    assert any("37" in e for e in errs)
    errs = verify({"title": "삼성전자 상승 전환", "body": "상승 전환입니다. 20일 연속 올랐습니다."}, inp)
    assert any("20" in e for e in errs)


def test_regime_entry_wording_allowed_but_trade_entry_banned():
    from chartlab.commentary import verify
    inp = {"종목명": "가", "기준일": "2026-12-15", "종가": 6920}
    ok = {"title": "가, 대세 하락 국면 진입", "body": "가는 2026-12-15에 대세 하락 국면으로 진입했습니다. 종가는 6920원입니다."}
    assert not [e for e in verify(ok, inp) if "금지" in e]
    bad = {"title": "가 진입 구간", "body": "가는 2026-12-15 진입 시점으로 보입니다. 종가는 6920원입니다."}
    assert any("진입" in e for e in verify(bad, inp))


def test_compat_parse_and_chain(monkeypatch):
    from chartlab.commentary import ClaudeClient, CompatClient, GeminiClient, make_client
    assert CompatClient._parse('```json\n{"title": "a", "body": "b"}\n```') == {"title": "a", "body": "b"}
    assert CompatClient._parse("no json") == {}
    for k in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY", "GROQ_API_KEY", "MISTRAL_API_KEY",
              "OPENAI_API_KEY", "LLM_PROVIDER", "GEMINI_MODEL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "q")
    c = make_client()
    assert isinstance(c, CompatClient) and c.provider == "groq" and c.model == "openai/gpt-oss-120b"
    for k in ("GEMINI_API_KEY", "MISTRAL_API_KEY", "OPENROUTER_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(k, "x")
    c = make_client()
    assert [getattr(x, "provider", type(x).__name__) for x in c.clients] == [
        "GeminiClient", "GeminiClient", "mistral", "groq", "openrouter", "ClaudeClient"]


def test_compat_missing_key_skips(monkeypatch):
    from chartlab.commentary import CompatClient, QuotaExceeded
    monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
    import pytest
    with pytest.raises(QuotaExceeded):
        CompatClient(provider="mistral").generate("s", "u")


def test_openai_body(monkeypatch):
    import chartlab.commentary as cm
    sent = {}

    class R:
        status_code = 200
        headers = {}
        text = ""

        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": '{"title": "t", "body": "b"}'}}]}

    import requests
    monkeypatch.setattr(requests, "post", lambda url, json, headers, timeout: sent.update(json) or R())
    c = cm.CompatClient(provider="openai", api_key="k", rpm=6000)
    assert c.generate("s", "u") == {"title": "t", "body": "b"}
    assert "temperature" not in sent and "max_tokens" not in sent and sent["max_completion_tokens"] == 2000
    assert sent["model"] == "gpt-6-luna" and sent["reasoning_effort"] == "low"
