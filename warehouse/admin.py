from django.contrib import admin

from .models import MovementLog, OccupancySnapshot, Pallet, Shuttle, StorageLocation


@admin.register(StorageLocation)
class StorageLocationAdmin(admin.ModelAdmin):
    list_display = ("code", "column", "row", "is_transfer_point")


@admin.register(Pallet)
class PalletAdmin(admin.ModelAdmin):
    list_display = ("pallet_number", "barcode", "item_name", "quantity", "status", "location")
    list_filter = ("status",)


@admin.register(Shuttle)
class ShuttleAdmin(admin.ModelAdmin):
    list_display = ("identifier", "status", "battery_percentage", "updated_at")


@admin.register(OccupancySnapshot)
class OccupancySnapshotAdmin(admin.ModelAdmin):
    list_display = ("date", "occupied_count", "free_count", "note")


@admin.register(MovementLog)
class MovementLogAdmin(admin.ModelAdmin):
    list_display = ("action", "pallet_number", "location_code", "performed_by", "created_at")
