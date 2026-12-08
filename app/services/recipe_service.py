"""CAD-FIC-01..04 — recipes (fichas técnicas). Simulation (CAD-FIC-05) lives in production_service."""

from __future__ import annotations

from app.core import audit
from app.core.auth import current_user_id, require_role
from app.core.db import UnitOfWork, read
from app.core.errors import BusinessRuleError, ValidationError
from app.core.validation import validate
from app.repositories import base_repo, recipe_repo
from app.schemas.master_data import RecipeIn

ROLES_EDIT = ("manager", "production")
ROLES_VIEW = ("manager", "production", "sales")


@require_role(*ROLES_VIEW)
def list_recipes(product_id: int | None = None, only_active: bool = False) -> list[dict]:
    with read() as uow:
        return recipe_repo.list_recipes(uow, product_id, only_active)


@require_role(*ROLES_VIEW)
def get_recipe(recipe_id: int) -> dict:
    with read() as uow:
        recipe = recipe_repo.get_recipe(uow, recipe_id)
        recipe["items"] = recipe_repo.recipe_items(uow, recipe_id)
        return recipe


@require_role(*ROLES_EDIT)
def create_recipe_version(data: dict) -> int:
    """Create version N+1 (active) and deactivate the current active recipe of the product (RN38)."""
    dto = validate(RecipeIn, data)
    with UnitOfWork() as uow:
        ids = [dto.product_id, dto.raw_material_id] + ([dto.by_product_id] if dto.by_product_id else []) \
            + [i.input_id for i in dto.items]
        products = recipe_repo.products_by_ids(uow, ids)

        product = products.get(dto.product_id)
        if not product or product["category"] != "finished_good":
            raise ValidationError("A ficha técnica deve ser de um produto acabado.")
        raw = products.get(dto.raw_material_id)
        if not raw or raw["category"] not in ("raw_material", "by_product"):
            raise ValidationError("A matéria-prima deve ser leite cru (matéria-prima) ou um subproduto (soro).")
        if dto.by_product_id is not None:
            bp = products.get(dto.by_product_id)
            if not bp or bp["category"] != "by_product":
                raise ValidationError("O subproduto informado deve ser da categoria Subproduto.")
            if dto.by_product_id == dto.raw_material_id:
                raise ValidationError("O subproduto não pode ser a própria matéria-prima.")
            if not dto.expected_by_product:
                raise ValidationError("Informe a quantidade de subproduto esperada.")
        seen: set[int] = set()
        for item in dto.items:
            inp = products.get(item.input_id)
            if not inp or inp["category"] != "production_input":
                raise ValidationError("Os itens da ficha devem ser insumos de produção.")
            if item.input_id in seen:
                raise ValidationError(f"O insumo {inp['name']} aparece mais de uma vez.")
            seen.add(item.input_id)
        inactive = [p["name"] for p in products.values() if not p["active"]]
        if inactive:
            raise BusinessRuleError("RN04", "Produtos inativos na ficha: " + ", ".join(inactive))

        version = recipe_repo.next_version(uow, dto.product_id)
        recipe_repo.deactivate_product_recipes(uow, dto.product_id)
        recipe_id = uow.insert("recipe", {
            "product_id": dto.product_id,
            "version": version,
            "raw_material_id": dto.raw_material_id,
            "base_quantity": dto.base_quantity,
            "expected_yield": dto.expected_yield,
            "by_product_id": dto.by_product_id,
            "expected_by_product": dto.expected_by_product if dto.by_product_id else None,
            "active": True,
            "notes": dto.notes,
            "created_by": current_user_id(),
        })
        for item in dto.items:
            uow.insert("recipe_item", {"recipe_id": recipe_id, "input_id": item.input_id, "quantity": item.quantity})
        audit.log(uow, "create", "recipe", recipe_id,
                  {"product": product["name"], "version": version, "items": len(dto.items)})
        return recipe_id


@require_role(*ROLES_EDIT)
def activate_recipe(recipe_id: int) -> None:
    with UnitOfWork() as uow:
        recipe = base_repo.get(uow, "recipe", recipe_id, lock=True)
        if recipe["active"]:
            return
        recipe_repo.deactivate_product_recipes(uow, recipe["product_id"])
        uow.execute("update recipe set active = true where id = :id", id=recipe_id)
        audit.log(uow, "update", "recipe", recipe_id, {"activated_version": recipe["version"]})
