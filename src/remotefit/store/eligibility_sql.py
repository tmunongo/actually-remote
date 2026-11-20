"""The SQL equivalent of domain.evaluate/verdict. Guarded by cross-audience parity."""

from sqlalchemy import and_, case, exists, func, or_, select

from remotefit.domain.audience import Audience
from remotefit.domain.eligibility import LABELS, Policy
from remotefit.store.models import metadata


def projection(audience: Audience, policy: Policy):
    scope = metadata.tables["job_scope"]
    c = scope.c
    allowed = metadata.tables["job_scope_country"]
    excluded = metadata.tables["job_scope_excluded"]
    resident_excluded = exists(
        select(1).where(
            excluded.c.job_id == c.job_id, excluded.c.country == audience.resident_country
        )
    )
    country_match = exists(
        select(1).where(
            allowed.c.job_id == c.job_id,
            allowed.c.country.in_({audience.resident_country} | audience.authorized_countries),
        )
    )
    own = audience.utc_offset
    delta = audience.max_tz_difference_hours
    inside = and_(c.utc_offset_min <= own, c.utc_offset_max >= own)
    overlap = and_(c.utc_offset_min <= own + delta, c.utc_offset_max >= own - delta)
    geographic = case(
        (resident_excluded, "no"),
        (c.kind == "unknown", None),
        (c.kind == "worldwide", "yes"),
        (c.kind.in_(["countries", "regions"]), case((country_match, "yes"), else_="no")),
        (
            c.kind == "timezone",
            case(
                (or_(c.utc_offset_min.is_(None), c.utc_offset_max.is_(None)), "maybe"),
                (inside, "yes"),
                (overlap, "maybe"),
                else_="no",
            ),
        ),
        else_=None,
    )
    geography = (
        select(scope, geographic.label("geographic")).cte("geographic").prefix_with("MATERIALIZED")
    )
    c = geography.c
    match = case(
        (and_(c.geographic == "yes", c.timezone_approximate == 1), "maybe"), else_=c.geographic
    )
    explicit = c.explicit == 1
    p = case(
        (and_(explicit, match == "yes"), policy.explicit_yes),
        (and_(explicit, match == "no"), policy.explicit_no),
        (and_(explicit, match == "maybe"), policy.explicit_maybe),
        else_=c.p_intl,
    )
    mismatch = and_(
        c.hiring_mode.not_in(["unknown", "any"]),
        c.hiring_mode.not_in(audience.accepted_hiring_modes),
    )
    probability = case((and_(mismatch, p.is_not(None)), func.min(p, policy.mode_cap)), else_=p)
    probabilities = (
        select(
            c.job_id,
            c.explicit,
            match.label("match"),
            mismatch.label("mismatch"),
            probability.label("probability"),
        )
        .cte("probabilities")
        .prefix_with("MATERIALIZED")
    )
    c = probabilities.c
    label = case(
        (and_(c.explicit == 1, c.match == "no"), "restricted"),
        (and_(c.mismatch, c.probability.is_(None)), "unlikely"),
        (c.probability.is_(None), "unclear"),
        (c.probability < policy.unlikely, "restricted"),
        (c.probability < policy.unclear, "unlikely"),
        (c.probability < policy.likely, "unclear"),
        (and_(c.explicit == 1, c.match == "yes", c.probability >= policy.confirmed), "confirmed"),
        else_="likely",
    )
    labels = (
        select(c.job_id, c.probability, label.label("label"))
        .cte("labels")
        .prefix_with("MATERIALIZED")
    )
    rank = case(*[(labels.c.label == name, i) for i, name in enumerate(LABELS)], else_=2)
    return select(labels, rank.label("rank")).cte("eligibility")
