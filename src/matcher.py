"""Multi-stage product matching and variant disambiguation engine."""

from __future__ import annotations

from typing import Optional

from rapidfuzz import fuzz

from src.models import CandidateMatch, CatalogProduct, FarmerItem, MatchResult
from src.normalizer import (
    extract_name_variants,
    normalize_unit_and_quantity,
    parse_pack_from_text,
)


def _quantities_match(
    qty_a: Optional[float],
    unit_a: Optional[str],
    qty_b: Optional[float],
    unit_b: Optional[str],
    tolerance: float = 0.05,
) -> Optional[bool]:
    """Compare two normalized (quantity, unit) pairs within a relative tolerance."""
    if unit_a is None or unit_b is None:
        return None
    if unit_a != unit_b:
        return False
    if qty_a is None or qty_b is None:
        return None
    if qty_a == 0 and qty_b == 0:
        return True
    denom = max(abs(qty_a), abs(qty_b))
    if denom == 0:
        return True
    return abs(qty_a - qty_b) / denom <= tolerance


def _evaluate_pack_match(
    farmer_item: FarmerItem,
    catalog_product: CatalogProduct,
) -> tuple[Optional[bool], str]:
    """Determine if farmer pack size/unit matches a catalog product variant."""
    f_qty, f_unit = normalize_unit_and_quantity(
        farmer_item.pack_size, farmer_item.unit
    )
    c_qty, c_unit = normalize_unit_and_quantity(
        catalog_product.quantity, catalog_product.unit
    )

    structured_match = _quantities_match(f_qty, f_unit, c_qty, c_unit)
    if structured_match is True:
        return True, f"Pack matched ({f_qty:g} {f_unit} == {c_qty:g} {c_unit})"

    # Secondary check: descriptive child_product_name (e.g., '950 - 1050 gm' for 1 kg)
    t_qty, t_unit = parse_pack_from_text(catalog_product.child_product_name)
    text_match = _quantities_match(f_qty, f_unit, t_qty, t_unit)
    if text_match is True:
        return (
            True,
            f"Pack matched via child description ({f_qty:g} {f_unit} ~= {t_qty:g} {t_unit})",
        )

    if structured_match is False or text_match is False:
        return (
            False,
            f"Pack mismatch: farmer={f_qty} {f_unit} vs catalog={c_qty} {c_unit}",
        )

    return None, "Pack size/unit indeterminate"


def score_name_similarity(
    farmer_variants: list[str],
    catalog_variants: list[str],
) -> tuple[float, str]:
    """Compute best name similarity score and method across normalized variants."""
    if not farmer_variants or not catalog_variants:
        return 0.0, "none"

    for fv in farmer_variants:
        if fv in catalog_variants:
            return 100.0, "exact_normalized"

    best_score = 0.0
    for fv in farmer_variants:
        for cv in catalog_variants:
            t_sort = fuzz.token_sort_ratio(fv, cv)
            t_set = fuzz.token_set_ratio(fv, cv)
            partial = fuzz.partial_ratio(fv, cv)
            # Weighted blend prevents short-token substring false positives
            blended = 0.45 * t_sort + 0.35 * t_set + 0.20 * partial
            if blended > best_score:
                best_score = blended

    return round(best_score, 2), "fuzzy_rapidfuzz"


class ProductMatcher:
    """Matches Farmer Extract items against Product Details catalog rows."""

    def __init__(
        self,
        catalog_products: list[CatalogProduct],
        *,
        match_threshold: float = 85.0,
        unmatched_threshold: float = 70.0,
        ambiguity_margin: float = 5.0,
        max_candidates: int = 5,
    ) -> None:
        self.catalog_products = catalog_products
        self.match_threshold = match_threshold
        self.unmatched_threshold = unmatched_threshold
        self.ambiguity_margin = ambiguity_margin
        self.max_candidates = max_candidates
        # Precompute normalized name variants for all catalog products
        self._catalog_variants: list[tuple[CatalogProduct, list[str]]] = [
            (prod, extract_name_variants(prod.parent_product_name))
            for prod in catalog_products
        ]

    def match_item(self, farmer_item: FarmerItem) -> MatchResult:
        """Match a single farmer item to the catalog and assign a decision bucket."""
        farmer_variants = extract_name_variants(farmer_item.product_name)
        scored: list[CandidateMatch] = []

        for prod, cat_variants in self._catalog_variants:
            name_score, method = score_name_similarity(farmer_variants, cat_variants)
            if name_score < self.unmatched_threshold:
                continue

            pack_match, pack_reason = _evaluate_pack_match(farmer_item, prod)
            bonus = 5.0 if pack_match is True else (-5.0 if pack_match is False else 0.0)
            combined_score = round(min(100.0, max(0.0, name_score + bonus)), 2)

            scored.append(
                CandidateMatch(
                    catalog_product=prod,
                    name_score=name_score,
                    pack_match=pack_match,
                    combined_score=combined_score,
                    match_method=method,
                    reason=pack_reason,
                )
            )

        if not scored:
            # Find best overall score below unmatched_threshold for diagnostic reporting
            best_below = self._find_best_below_threshold(farmer_variants)
            return MatchResult(
                farmer_item=farmer_item,
                status="UNMATCHED",
                matched_product=None,
                candidates=[best_below] if best_below else [],
                reason=f"No catalog candidate reached threshold ({self.unmatched_threshold}).",
            )

        scored.sort(
            key=lambda c: (
                c.name_score >= self.match_threshold,
                c.pack_match is True,
                c.combined_score,
                c.name_score,
            ),
            reverse=True,
        )
        top_candidates = scored[: self.max_candidates]
        high_conf = [c for c in scored if c.name_score >= self.match_threshold]

        if not high_conf:
            return MatchResult(
                farmer_item=farmer_item,
                status="AMBIGUOUS",
                matched_product=None,
                candidates=top_candidates,
                reason=(
                    f"Best score ({top_candidates[0].name_score}) is below auto-match "
                    f"threshold ({self.match_threshold})."
                ),
            )

        pack_matched = [c for c in high_conf if c.pack_match is True]
        if len(pack_matched) == 1:
            winner = pack_matched[0]
            return MatchResult(
                farmer_item=farmer_item,
                status="AUTO_MATCHED",
                matched_product=winner.catalog_product,
                candidates=top_candidates,
                reason=f"Unique high-confidence match ({winner.name_score}) with {winner.reason}.",
            )

        if len(pack_matched) > 1:
            gap = pack_matched[0].name_score - pack_matched[1].name_score
            if gap > self.ambiguity_margin:
                winner = pack_matched[0]
                return MatchResult(
                    farmer_item=farmer_item,
                    status="AUTO_MATCHED",
                    matched_product=winner.catalog_product,
                    candidates=top_candidates,
                    reason=f"Top pack-matched candidate leads by {gap:.2f} points.",
                )
            return MatchResult(
                farmer_item=farmer_item,
                status="AMBIGUOUS",
                matched_product=None,
                candidates=top_candidates,
                reason=(
                    f"Multiple pack-matched candidates within ambiguity margin "
                    f"({self.ambiguity_margin})."
                ),
            )

        # No candidate had pack_match is True
        if any(c.pack_match is False for c in high_conf):
            return MatchResult(
                farmer_item=farmer_item,
                status="AMBIGUOUS",
                matched_product=None,
                candidates=top_candidates,
                reason="Product name matched, but pack size/unit did not match any catalog variant.",
            )

        # Pack size indeterminate across all high-confidence candidates
        if len(high_conf) == 1 or (
            high_conf[0].name_score - high_conf[1].name_score > self.ambiguity_margin
        ):
            winner = high_conf[0]
            return MatchResult(
                farmer_item=farmer_item,
                status="AUTO_MATCHED",
                matched_product=winner.catalog_product,
                candidates=top_candidates,
                reason=f"Unique high-confidence name match ({winner.name_score}).",
            )

        return MatchResult(
            farmer_item=farmer_item,
            status="AMBIGUOUS",
            matched_product=None,
            candidates=top_candidates,
            reason="Multiple high-confidence candidates with indeterminate pack size.",
        )

    def _find_best_below_threshold(
        self, farmer_variants: list[str]
    ) -> Optional[CandidateMatch]:
        best_prod: Optional[CatalogProduct] = None
        best_score = -1.0
        best_method = "none"
        for prod, cat_variants in self._catalog_variants:
            score, method = score_name_similarity(farmer_variants, cat_variants)
            if score > best_score:
                best_score = score
                best_prod = prod
                best_method = method
        if best_prod is None or best_score <= 0:
            return None
        return CandidateMatch(
            catalog_product=best_prod,
            name_score=best_score,
            pack_match=None,
            combined_score=best_score,
            match_method=best_method,
            reason="Best candidate below unmatched threshold",
        )

    def match_all(self, farmer_items: list[FarmerItem]) -> list[MatchResult]:
        """Match all farmer items against the catalog."""
        return [self.match_item(item) for item in farmer_items]
