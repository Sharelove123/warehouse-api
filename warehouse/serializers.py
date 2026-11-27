from rest_framework import serializers

from .models import MovementLog, OccupancySnapshot, Pallet, Shuttle, StorageLocation


class PalletSerializer(serializers.ModelSerializer):
    location_code = serializers.CharField(source="location.code", read_only=True, default=None)
    loaded_by_username = serializers.CharField(
        source="loaded_by.username", read_only=True, default=None
    )

    class Meta:
        model = Pallet
        fields = (
            "id",
            "pallet_number",
            "barcode",
            "item_name",
            "quantity",
            "status",
            "location_code",
            "loaded_by_username",
            "loaded_at",
            "unloaded_at",
        )


class StorageLocationSerializer(serializers.ModelSerializer):
    is_occupied = serializers.SerializerMethodField()
    pallet = serializers.SerializerMethodField()

    class Meta:
        model = StorageLocation
        fields = (
            "code",
            "column",
            "row",
            "is_transfer_point",
            "is_occupied",
            "pallet",
        )

    def get_is_occupied(self, obj: StorageLocation) -> bool:
        if obj.is_transfer_point:
            return False
        pallet = getattr(obj, "current_pallet", None)
        return pallet is not None and pallet.status == Pallet.Status.STORED

    def get_pallet(self, obj: StorageLocation):
        if obj.is_transfer_point:
            return None
        pallet = getattr(obj, "current_pallet", None)
        if pallet is None or pallet.status != Pallet.Status.STORED:
            return None
        return PalletSerializer(pallet).data


class LoadPalletSerializer(serializers.Serializer):
    pallet_number = serializers.CharField(max_length=64, trim_whitespace=True)
    barcode = serializers.CharField(max_length=128, trim_whitespace=True)
    item_name = serializers.CharField(max_length=160, trim_whitespace=True)
    quantity = serializers.IntegerField(min_value=1, max_value=1_000_000)
    destination = serializers.CharField(max_length=2, trim_whitespace=True)

    def validate_pallet_number(self, value: str) -> str:
        if not value.strip():
            raise serializers.ValidationError("Pallet number is required.")
        return value.strip()

    def validate_barcode(self, value: str) -> str:
        if not value.strip():
            raise serializers.ValidationError("Barcode is required.")
        return value.strip()

    def validate_item_name(self, value: str) -> str:
        if not value.strip():
            raise serializers.ValidationError("Item/product name is required.")
        return value.strip()


class UnloadPalletSerializer(serializers.Serializer):
    location = serializers.CharField(max_length=2, trim_whitespace=True)


class ShuttleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Shuttle
        fields = ("identifier", "status", "battery_percentage", "updated_at")


class OccupancySnapshotSerializer(serializers.ModelSerializer):
    total_capacity = serializers.SerializerMethodField()

    class Meta:
        model = OccupancySnapshot
        fields = ("date", "occupied_count", "free_count", "total_capacity", "note")

    def get_total_capacity(self, obj: OccupancySnapshot) -> int:
        return obj.occupied_count + obj.free_count


class MovementLogSerializer(serializers.ModelSerializer):
    performed_by_username = serializers.CharField(
        source="performed_by.username", read_only=True, default=None
    )

    class Meta:
        model = MovementLog
        fields = (
            "id",
            "action",
            "pallet_number",
            "barcode",
            "item_name",
            "quantity",
            "location_code",
            "performed_by_username",
            "created_at",
        )
