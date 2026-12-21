"""Compatibility entry points for the authorized professional LLM workflow."""


def assess_fields(*args, **kwargs):
    from .core import _professional_workflow

    _professional_workflow()
    from professional_semantics.llm import assess_fields as implementation

    return implementation(*args, **kwargs)


def suggest_search_terms(*args, **kwargs):
    from .core import _professional_workflow

    _professional_workflow()
    from professional_semantics.llm import suggest_search_terms as implementation

    return implementation(*args, **kwargs)
