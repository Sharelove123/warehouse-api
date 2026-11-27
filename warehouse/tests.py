import os
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import User
from warehouse.models import OccupancySnapshot, Pallet, Shuttle, StorageLocation
from warehouse.services import ensure_base_warehouse_state


class WarehouseApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        ensure_base_warehouse_state()
        self.admin = User.objects.create_user(
            username="admin_test",
            password="AdminPass123!",
            role=User.Role.ADMIN,
            is_staff=True,
        )
        self.auditor = User.objects.create_user(
            username="auditor_test",
            password="AuditorPass123!",
            role=User.Role.AUDITOR,
        )
        self.technician = User.objects.create_user(
            username="tech_test",
            password="TechPass123!",
            role=User.Role.TECHNICIAN,
        )

    def _auth_as(self, user: User):
        self.client.force_authenticate(user=user)

    def test_health_endpoint_unauthenticated(self):
        resp = self.client.get("/health/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.json()["status"], "ok")

    def test_grid_has_25_cells_and_a1_transfer_point(self):
        self._auth_as(self.auditor)
        resp = self.client.get("/api/warehouse/map/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.json()
        self.assertEqual(len(data["locations"]), 25)
        self.assertEqual(data["summary"]["total_storage"], 24)
        a1 = next(cell for cell in data["locations"] if cell["code"] == "A1")
        self.assertTrue(a1["is_transfer_point"])

    def test_load_and_unload_workflow_and_validation(self):
        self._auth_as(self.technician)

        # Reject loading into A1 transfer point
        bad_a1 = self.client.post(
            "/api/warehouse/load/",
            {
                "pallet_number": "PLT-900",
                "barcode": "999000111",
                "item_name": "Copper Coil",
                "quantity": 5,
                "destination": "A1",
            },
            format="json",
        )
        self.assertEqual(bad_a1.status_code, status.HTTP_400_BAD_REQUEST)

        # Load into B2
        ok_load = self.client.post(
            "/api/warehouse/load/",
            {
                "pallet_number": "PLT-901",
                "barcode": "999000112",
                "item_name": "Copper Coil",
                "quantity": 10,
                "destination": "B2",
            },
            format="json",
        )
        self.assertEqual(ok_load.status_code, status.HTTP_201_CREATED)
        self.assertEqual(ok_load.json()["summary"]["occupied_count"], 1)

        # Reject duplicate active pallet number
        dup_pallet = self.client.post(
            "/api/warehouse/load/",
            {
                "pallet_number": "PLT-901",
                "barcode": "999000113",
                "item_name": "Steel Rod",
                "quantity": 3,
                "destination": "C2",
            },
            format="json",
        )
        self.assertEqual(dup_pallet.status_code, status.HTTP_400_BAD_REQUEST)

        # Unload B2
        ok_unload = self.client.post(
            "/api/warehouse/unload/",
            {"location": "B2"},
            format="json",
        )
        self.assertEqual(ok_unload.status_code, status.HTTP_200_OK)
        self.assertEqual(ok_unload.json()["summary"]["occupied_count"], 0)
        self.assertEqual(
            Pallet.objects.filter(pallet_number="PLT-901", status=Pallet.Status.UNLOADED).count(),
            1,
        )

    def test_rbac_enforcement(self):
        # Auditor cannot load, unload, or manage users
        self._auth_as(self.auditor)
        self.assertEqual(
            self.client.post("/api/warehouse/load/", {}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post("/api/warehouse/unload/", {}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(self.client.get("/api/admin/users/").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            self.client.get("/api/auditor/dashboard/").status_code, status.HTTP_200_OK
        )

        # Technician cannot view auditor dashboard or manage users
        self._auth_as(self.technician)
        self.assertEqual(
            self.client.get("/api/auditor/dashboard/").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(self.client.get("/api/admin/users/").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get("/api/shuttle/").status_code, status.HTTP_200_OK)

    def test_admin_user_management(self):
        self._auth_as(self.admin)
        create_resp = self.client.post(
            "/api/admin/users/",
            {
                "username": "new_tech",
                "password": "NewTechPassword123",
                "role": User.Role.TECHNICIAN,
            },
            format="json",
        )
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        new_id = create_resp.json()["id"]

        # Reset password
        reset_resp = self.client.post(
            f"/api/admin/users/{new_id}/reset-password/",
            {"password": "UpdatedPassword123"},
            format="json",
        )
        self.assertEqual(reset_resp.status_code, status.HTTP_200_OK)

        # Login with new password
        self.client.force_authenticate(user=None)
        login_resp = self.client.post(
            "/api/auth/login/",
            {"username": "new_tech", "password": "UpdatedPassword123"},
            format="json",
        )
        self.assertEqual(login_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(login_resp.json()["user"]["role"], User.Role.TECHNICIAN)

        # Admin removes user access
        self._auth_as(self.admin)
        del_resp = self.client.delete(f"/api/admin/users/{new_id}/")
        self.assertEqual(del_resp.status_code, status.HTTP_204_NO_CONTENT)

    def test_seed_demo_is_idempotent(self):
        env = {
            "EVAL_ADMIN_USERNAME": "demo_admin",
            "EVAL_ADMIN_PASSWORD": "LocalAdminPassword123",
            "EVAL_AUDITOR_USERNAME": "demo_auditor",
            "EVAL_AUDITOR_PASSWORD": "LocalAuditorPassword123",
            "EVAL_TECHNICIAN_USERNAME": "demo_technician",
            "EVAL_TECHNICIAN_PASSWORD": "LocalTechPassword123",
        }
        with patch.dict(os.environ, env):
            call_command("seed_demo", stdout=StringIO())
            first_user_count = User.objects.count()
            first_pallet_count = Pallet.objects.count()
            first_history_count = OccupancySnapshot.objects.count()

            # Add a non-demo pallet
            self._auth_as(self.technician)
            self.client.post(
                "/api/warehouse/load/",
                {
                    "pallet_number": "PLT-NON-DEMO",
                    "barcode": "123456789",
                    "item_name": "Custom Item",
                    "quantity": 7,
                    "destination": "E5",
                },
                format="json",
            )

            # Re-run seed_demo
            call_command("seed_demo", stdout=StringIO())
            self.assertEqual(User.objects.count(), first_user_count)
            self.assertEqual(OccupancySnapshot.objects.count(), first_history_count)
            self.assertEqual(Pallet.objects.count(), first_pallet_count + 1)
            self.assertTrue(
                Pallet.objects.filter(pallet_number="PLT-NON-DEMO", status=Pallet.Status.STORED).exists()
            )
            self.assertEqual(StorageLocation.objects.count(), 25)
            self.assertEqual(Shuttle.objects.count(), 1)

    def test_auditor_movements_pagination_and_filters(self):
        # Technician cannot query movements directly
        self._auth_as(self.technician)
        self.assertEqual(
            self.client.get("/api/auditor/movements/").status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Create 4 movements (3 LOADs, 1 UNLOAD)
        for idx, code in enumerate(["B1", "C1", "D1"], start=1):
            self.client.post(
                "/api/warehouse/load/",
                {
                    "pallet_number": f"PLT-MOVE-{idx}",
                    "barcode": f"8800000{idx}",
                    "item_name": f"Gearbox {idx}",
                    "quantity": idx * 2,
                    "destination": code,
                },
                format="json",
            )
        self.client.post(
            "/api/warehouse/unload/",
            {"location": "C1"},
            format="json",
        )

        self._auth_as(self.auditor)
        page1 = self.client.get("/api/auditor/movements/?page=1&page_size=2")
        self.assertEqual(page1.status_code, status.HTTP_200_OK)
        body1 = page1.json()
        self.assertEqual(len(body1["results"]), 2)
        self.assertEqual(body1["pagination"]["total_count"], 4)
        self.assertEqual(body1["pagination"]["total_pages"], 2)
        self.assertTrue(body1["pagination"]["has_next"])
        self.assertFalse(body1["pagination"]["has_previous"])
        self.assertEqual(body1["results"][0]["action"], "UNLOAD")
        self.assertEqual(body1["results"][0]["location_code"], "C1")

        page2 = self.client.get("/api/auditor/movements/?page=2&page_size=2")
        body2 = page2.json()
        self.assertEqual(len(body2["results"]), 2)
        self.assertFalse(body2["pagination"]["has_next"])
        self.assertTrue(body2["pagination"]["has_previous"])

        # Action filter
        unloads = self.client.get("/api/auditor/movements/?action=UNLOAD")
        self.assertEqual(unloads.json()["pagination"]["total_count"], 1)
        self.assertEqual(unloads.json()["results"][0]["pallet_number"], "PLT-MOVE-2")

        # Search filter by pallet number or cell
        filtered = self.client.get("/api/auditor/movements/?action=LOAD&q=PLT-MOVE-3")
        self.assertEqual(filtered.json()["pagination"]["total_count"], 1)
        self.assertEqual(filtered.json()["results"][0]["location_code"], "D1")
