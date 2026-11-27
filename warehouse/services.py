from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import MovementLog, OccupancySnapshot, Pallet, Shuttle, StorageLocation

GRID_COLUMNS = ("A", "B", "C", "D", "E")
GRID_ROWS = (1, 2, 3, 4, 5)
TOTAL_STORAGE_CELLS = 24


def ensure_base_warehouse_state() -> None:
    """Idempotently ensure the 5x5 grid locations and default shuttle exist."""
    existing_codes = set(StorageLocation.objects.values_list("code", flat=True))
    missing = []
    for row in GRID_ROWS:
        for col in GRID_COLUMNS:
            code = f"{col}{row}"
            if code not in existing_codes:
                missing.append(
                    StorageLocation(
                        code=code,
                        column=col,
                        row=row,
                        is_transfer_point=(code == "A1"),
                    )
                )
    if missing:
        StorageLocation.objects.bulk_create(missing, ignore_conflicts=True)

    if not Shuttle.objects.exists():
        Shuttle.objects.get_or_create(
            identifier="SHUTTLE-01",
            defaults={
                "status": Shuttle.Status.IDLE,
                "battery_percentage": 94,
            },
        )


def compute_warehouse_summary() -> dict[str, int]:
    """Return current occupied and free counts across the 24 storage cells."""
    occupied = Pallet.objects.filter(
        status=Pallet.Status.STORED,
        location__is_transfer_point=False,
    ).count()
    return {
        "total_storage": TOTAL_STORAGE_CELLS,
        "occupied_count": occupied,
        "free_count": max(0, TOTAL_STORAGE_CELLS - occupied),
    }


def sync_today_snapshot() -> OccupancySnapshot:
    """Persist today's live occupancy snapshot so 7-day history matches current state."""
    summary = compute_warehouse_summary()
    today = timezone.localdate()
    snapshot, _ = OccupancySnapshot.objects.update_or_create(
        date=today,
        defaults={
            "occupied_count": summary["occupied_count"],
            "free_count": summary["free_count"],
            "note": "Live warehouse occupancy count",
        },
    )
    return snapshot


def load_pallet(
    *,
    pallet_number: str,
    barcode: str,
    item_name: str,
    quantity: int,
    destination_code: str,
    user,
) -> tuple[Pallet, StorageLocation]:
    """Palletize at A1 and transfer immediately to an empty storage location."""
    ensure_base_warehouse_state()
    normalized_code = destination_code.strip().upper()
    cleaned_pallet = pallet_number.strip()
    cleaned_barcode = barcode.strip()
    cleaned_item = item_name.strip()

    with transaction.atomic():
        location = (
            StorageLocation.objects.select_for_update()
            .filter(code=normalized_code)
            .first()
        )
        if location is None:
            raise ValidationError({"destination": f"Unknown location '{normalized_code}'."})
        if location.is_transfer_point:
            raise ValidationError(
                {"destination": "A1 is the transient transfer point and cannot store pallets."}
            )
        if hasattr(location, "current_pallet") and location.current_pallet is not None:
            raise ValidationError(
                {"destination": f"Location {normalized_code} is already occupied."}
            )
        if Pallet.objects.filter(
            pallet_number__iexact=cleaned_pallet,
            status=Pallet.Status.STORED,
        ).exists():
            raise ValidationError(
                {"pallet_number": f"Pallet '{cleaned_pallet}' is already stored in the warehouse."}
            )

        try:
            pallet = Pallet.objects.create(
                pallet_number=cleaned_pallet,
                barcode=cleaned_barcode,
                item_name=cleaned_item,
                quantity=quantity,
                status=Pallet.Status.STORED,
                location=location,
                loaded_by=user,
            )
        except IntegrityError as exc:
            raise ValidationError(
                {"detail": "Location or pallet number conflict occurred. Please retry."}
            ) from exc

        MovementLog.objects.create(
            action=MovementLog.Action.LOAD,
            pallet_number=pallet.pallet_number,
            barcode=pallet.barcode,
            item_name=pallet.item_name,
            quantity=pallet.quantity,
            location_code=location.code,
            performed_by=user,
        )
        Shuttle.objects.filter(identifier="SHUTTLE-01").update(updated_at=timezone.now())
        sync_today_snapshot()
        return pallet, location


def unload_pallet(*, location_code: str, user) -> tuple[Pallet, StorageLocation]:
    """Return a stored pallet to A1 and remove it from warehouse stock."""
    ensure_base_warehouse_state()
    normalized_code = location_code.strip().upper()

    with transaction.atomic():
        location = (
            StorageLocation.objects.select_for_update()
            .filter(code=normalized_code)
            .first()
        )
        if location is None:
            raise ValidationError({"location": f"Unknown location '{normalized_code}'."})
        if location.is_transfer_point:
            raise ValidationError(
                {"location": "A1 is the transfer point and does not hold stored pallets."}
            )

        pallet = (
            Pallet.objects.select_for_update()
            .filter(location=location, status=Pallet.Status.STORED)
            .first()
        )
        if pallet is None:
            raise ValidationError(
                {"location": f"Location {normalized_code} is already free."}
            )

        pallet.status = Pallet.Status.UNLOADED
        pallet.location = None
        pallet.unloaded_by = user
        pallet.unloaded_at = timezone.now()
        pallet.save(update_fields=["status", "location", "unloaded_by", "unloaded_at"])

        MovementLog.objects.create(
            action=MovementLog.Action.UNLOAD,
            pallet_number=pallet.pallet_number,
            barcode=pallet.barcode,
            item_name=pallet.item_name,
            quantity=pallet.quantity,
            location_code=location.code,
            performed_by=user,
        )
        Shuttle.objects.filter(identifier="SHUTTLE-01").update(updated_at=timezone.now())
        sync_today_snapshot()
        return pallet, location
