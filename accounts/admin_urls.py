from django.urls import path

from .views import (
    AdminUserDetailView,
    AdminUserListCreateView,
    AdminUserResetPasswordView,
)

urlpatterns = [
    path("users/", AdminUserListCreateView.as_view(), name="admin-users-list"),
    path("users/<int:pk>/", AdminUserDetailView.as_view(), name="admin-users-detail"),
    path(
        "users/<int:pk>/reset-password/",
        AdminUserResetPasswordView.as_view(),
        name="admin-users-reset-password",
    ),
]
