from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenRefreshView

from .models import User
from .permissions import IsAdminRole
from .serializers import (
    CreateUserSerializer,
    LoginSerializer,
    ResetPasswordSerializer,
    UpdateUserSerializer,
    UserSerializer,
)


class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(serializer.validated_data, status=status.HTTP_200_OK)


class RefreshView(TokenRefreshView):
    permission_classes = [AllowAny]


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data, status=status.HTTP_200_OK)


class AdminUserListCreateView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, _request):
        users = User.objects.all().order_by("role", "username")
        return Response(UserSerializer(users, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = CreateUserSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class AdminUserDetailView(APIView):
    permission_classes = [IsAdminRole]

    def patch(self, request, pk: int):
        target = get_object_or_404(User, pk=pk)
        serializer = UpdateUserSerializer(target, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)

        next_role = serializer.validated_data.get("role", target.role)
        next_active = serializer.validated_data.get("is_active", target.is_active)

        if target.pk == request.user.pk:
            if not next_active:
                return Response(
                    {"detail": "You cannot deactivate your own admin account."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if next_role != User.Role.ADMIN:
                return Response(
                    {"detail": "You cannot remove your own admin role."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        if target.role == User.Role.ADMIN and (next_role != User.Role.ADMIN or not next_active):
            other_active_admins = (
                User.objects.filter(role=User.Role.ADMIN, is_active=True)
                .exclude(pk=target.pk)
                .count()
            )
            if other_active_admins == 0:
                return Response(
                    {"detail": "At least one active admin user must remain."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        updated = serializer.save()
        updated.is_staff = updated.role == User.Role.ADMIN
        updated.save(update_fields=["is_staff"])
        return Response(UserSerializer(updated).data, status=status.HTTP_200_OK)

    def delete(self, request, pk: int):
        target = get_object_or_404(User, pk=pk)
        if target.pk == request.user.pk:
            return Response(
                {"detail": "You cannot delete your own account."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if target.role == User.Role.ADMIN and target.is_active:
            other_active_admins = (
                User.objects.filter(role=User.Role.ADMIN, is_active=True)
                .exclude(pk=target.pk)
                .count()
            )
            if other_active_admins == 0:
                return Response(
                    {"detail": "At least one active admin user must remain."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        target.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class AdminUserResetPasswordView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request, pk: int):
        target = get_object_or_404(User, pk=pk)
        serializer = ResetPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        target.set_password(serializer.validated_data["password"])
        target.save(update_fields=["password"])
        return Response({"detail": "Password updated successfully."}, status=status.HTTP_200_OK)
