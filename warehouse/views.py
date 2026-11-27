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


class AuditorDashboardView(APIView):
    permission_classes = [IsAuditorOrAdminRole]

    def get(self, _request):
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
        recent_movements = MovementLog.objects.select_related("performed_by").order_by(
            "-created_at"
        )[:15]

        return Response(
            {
                "summary": {
                    **summary,
                    "utilization_pct": utilization_pct,
                },
                "history_7d": OccupancySnapshotSerializer(history_7d, many=True).data,
                "active_pallets": PalletSerializer(active_pallets, many=True).data,
                "recent_movements": MovementLogSerializer(recent_movements, many=True).data,
            },
            status=status.HTTP_200_OK,
        )
