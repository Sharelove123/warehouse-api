import math

from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAuditorOrAdminRole, IsTechnicianOrAdminRole

from .models import MovementLog, OccupancySnapshot, Pallet, Shuttle, StorageLocation
from .serializers import (
    LoadPalletSerializer,
    MovementLogSerializer,
    OccupancySnapshotSerializer,
    PalletSerializer,
    ShuttleSerializer,
    StorageLocationSerializer,
    UnloadPalletSerializer,
)
from .services import (
    compute_warehouse_summary,
    ensure_base_warehouse_state,
    load_pallet,
    sync_today_snapshot,
    unload_pallet,
)


class WarehouseMapView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, _request):
        ensure_base_warehouse_state()
        locations = StorageLocation.objects.select_related(
            "current_pallet", "current_pallet__loaded_by"
        ).order_by("row", "column")
        summary = compute_warehouse_summary()
        return Response(
            {
                "locations": StorageLocationSerializer(locations, many=True).data,
                "summary": summary,
                "server_time": timezone.now().isoformat(),
            },
            status=status.HTTP_200_OK,
        )


class LoadPalletView(APIView):
    permission_classes = [IsTechnicianOrAdminRole]

    def post(self, request):
        serializer = LoadPalletSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        pallet, location = load_pallet(
            pallet_number=serializer.validated_data["pallet_number"],
            barcode=serializer.validated_data["barcode"],
            item_name=serializer.validated_data["item_name"],
            quantity=serializer.validated_data["quantity"],
            destination_code=serializer.validated_data["destination"],
            user=request.user,
        )
        return Response(
            {
                "detail": f"Pallet {pallet.pallet_number} loaded via A1 to {location.code}.",
                "pallet": PalletSerializer(pallet).data,
                "summary": compute_warehouse_summary(),
            },
            status=status.HTTP_201_CREATED,
        )


class UnloadPalletView(APIView):
    permission_classes = [IsTechnicianOrAdminRole]

    def post(self, request):
        serializer = UnloadPalletSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        pallet, location = unload_pallet(
            location_code=serializer.validated_data["location"],
            user=request.user,
        )
        return Response(
            {
                "detail": f"Pallet {pallet.pallet_number} returned to A1 from {location.code} and removed from stock.",
                "pallet": PalletSerializer(pallet).data,
                "location_code": location.code,
                "summary": compute_warehouse_summary(),
            },
            status=status.HTTP_200_OK,
        )


class ShuttleStatusView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, _request):
        ensure_base_warehouse_state()
        shuttle = Shuttle.objects.order_by("identifier").first()
        return Response(ShuttleSerializer(shuttle).data, status=status.HTTP_200_OK)


def _parse_positive_int(raw_value: str | None, default: int, *, minimum: int = 1, maximum: int = 100) -> int:
    try:
        parsed = int(str(raw_value).strip())
    except (TypeError, ValueError):
        return default
    return max(minimum, min(parsed, maximum))


def _query_paginated_movements(request) -> tuple[list[dict], dict]:
    """Return filtered, paginated movement logs and pagination metadata without N+1 queries."""
    action = (request.query_params.get("action") or "").strip().upper()
    search = (request.query_params.get("q") or "").strip()
    page_size = _parse_positive_int(
        request.query_params.get("page_size"), default=10, minimum=1, maximum=50
    )
    requested_page = _parse_positive_int(
        request.query_params.get("page"), default=1, minimum=1, maximum=10_000
    )

    qs = MovementLog.objects.select_related("performed_by").order_by("-created_at", "-id")
    if action in (MovementLog.Action.LOAD, MovementLog.Action.UNLOAD):
        qs = qs.filter(action=action)
    if search:
        qs = qs.filter(
            Q(pallet_number__icontains=search)
            | Q(barcode__icontains=search)
            | Q(item_name__icontains=search)
            | Q(location_code__icontains=search)
            | Q(performed_by__username__icontains=search)
        )

    total_count = qs.count()
    total_pages = max(1, math.ceil(total_count / page_size))
    page = min(requested_page, total_pages)
    offset = (page - 1) * page_size
    rows = list(qs[offset : offset + page_size])

    pagination = {
        "page": page,
        "page_size": page_size,
        "total_count": total_count,
        "total_pages": total_pages,
        "has_next": page < total_pages,
        "has_previous": page > 1,
    }
    return MovementLogSerializer(rows, many=True).data, pagination


class AuditorDashboardView(APIView):
    permission_classes = [IsAuditorOrAdminRole]

    def get(self, request):
        ensure_base_warehouse_state()
        sync_today_snapshot()

        summary = compute_warehouse_summary()
        total = summary["total_storage"] or 24
        utilization_pct = round((summary["occupied_count"] / total) * 100, 1)

        history_qs = OccupancySnapshot.objects.order_by("-date")[:7]
        history_7d = list(reversed(list(history_qs)))

        active_pallets = (
            Pallet.objects.filter(status=Pallet.Status.STORED)
            .select_related("location", "loaded_by")
            .order_by("location__row", "location__column")
        )
        recent_movements, movements_pagination = _query_paginated_movements(request)

        return Response(
            {
                "summary": {
                    **summary,
                    "utilization_pct": utilization_pct,
                },
                "history_7d": OccupancySnapshotSerializer(history_7d, many=True).data,
                "active_pallets": PalletSerializer(active_pallets, many=True).data,
                "recent_movements": recent_movements,
                "movements_pagination": movements_pagination,
            },
            status=status.HTTP_200_OK,
        )


class AuditorMovementsView(APIView):
    permission_classes = [IsAuditorOrAdminRole]

    def get(self, request):
        results, pagination = _query_paginated_movements(request)
        return Response(
            {
                "results": results,
                "pagination": pagination,
            },
            status=status.HTTP_200_OK,
        )
