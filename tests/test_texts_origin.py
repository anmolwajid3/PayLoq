"""The language model writes the descriptive texts, and the run records which model."""

from __future__ import annotations

from payloq_llm.adapters import StubLlmAdapter, input_from_text
from payloq_schemas.models import InvoiceDescriptiveTexts

TEXT = "Pieni kahvila Tampereella, myynti kasvaa hitaasti ja kassa riittää."
OPTIONS = {"industry": "cafe", "company_size": "small", "months": 12, "language": "fi"}


class _Writer(StubLlmAdapter):
    name = "writer"
    model = "qwen-test:7b"

    def generate_invoice_texts(self, **_kwargs) -> InvoiceDescriptiveTexts:
        return InvoiceDescriptiveTexts(
            sales_counterparties=["Kahvila Aamu Oy", "Leipomo Kulma"],
            purchase_counterparties=["Paahtimo Musta Oy"],
            sales_descriptions=["Kahvitarjoilu kokoukseen", "Leivonnaiset 12 kpl"],
            purchase_descriptions=["Kahvipavut"],
            language="fi",
        )


class _Broken(_Writer):
    def generate_invoice_texts(self, **_kwargs) -> InvoiceDescriptiveTexts:
        raise RuntimeError("the reply was not JSON")


def test_texts_written_by_the_model_are_credited_to_it() -> None:
    inp = input_from_text(text=TEXT, adapter=_Writer(), language="fi", options=dict(OPTIONS))
    texts = inp.invoice_texts
    assert texts is not None
    assert texts.written_by == "qwen-test:7b"
    assert "Kahvila Aamu Oy" in texts.sales_counterparties
    # "Leivonnaiset 12 kpl" has a figure, so code cleaned it.
    assert texts.source == "mixed"
    assert texts.replaced == 1


def test_built_in_texts_say_why() -> None:
    inp = input_from_text(text=TEXT, adapter=_Broken(), language="fi", options=dict(OPTIONS))
    texts = inp.invoice_texts
    assert texts is not None
    assert texts.source == "built_in"
    assert texts.written_by is None
    assert "not JSON" in (texts.reason or "")
