"""Stable public compatibility facade for Portfolio workflows."""

from ._portfolio_intake import inspect_portfolio_intake  # noqa: F401
from ._portfolio_plan import _fragment_collections  # noqa: F401
from ._portfolio_models import (  # noqa: F401
    PortfolioBuildRequest,
    PortfolioBuildResult,
    PortfolioSourceLanes,
)
from ._portfolio_normalization import (  # noqa: F401
    normalize_odps_product as _normalize_odps_product,
)
from ._portfolio_prompting import (  # noqa: F401
    chunk_localization_strings as _chunk_localization_strings,
    extract_yaml_text as _extract_yaml_text,
    parse_executive_summary,
    parse_portfolio_localization,
    parse_portfolio_plan,
    render_portfolio_build_prompt,
    render_portfolio_executive_summary_prompt,
)
from ._portfolio_rendering import (  # noqa: F401
    explain_portfolio,
    load_portfolio_workspace,
    render_portfolio,
    render_portfolio_html,
)
from ._portfolio_workflows import (  # noqa: F401
    PortfolioPipeline,
    build_portfolio,
    localize_portfolio,
    refresh_portfolio,
    sync_portfolio,
)
from .portfolio_budget import (  # noqa: F401
    reduce_source_lanes_for_prompt as _reduce_source_lanes_for_prompt,
)

# Compatibility for existing SDK consumers and regression checks.
from ._portfolio_plan import (  # noqa: F401
    _filter_delta_plan_by_changed_lanes,
    _identity_registry,
    _merge_portfolio_plans,
    _reconcile_plan_identity,
    _source_signal_description,
    _source_signal_title,
    _unique_signal_id,
)
from ._portfolio_normalization import _unique_named_items  # noqa: F401
from ._portfolio_rendering import _validate_executive_summary  # noqa: F401
from ._portfolio_html import (  # noqa: F401
    _priority_evidence_type,
    _render_swot_item,
    _resolve_named_ref,
    _resolve_product,
)
from ._portfolio_workflows import (  # noqa: F401
    _generate_checked_artifacts,
    _parse_executive_summary_with_repair,
    _parse_portfolio_localization_with_repair,
    _parse_portfolio_plan_with_repair,
    _preserve_unreadable_sources,
    _publish_checked_artifacts,
    _snapshot_existing_workspace,
    _write_fallback_product_artifacts,
)
