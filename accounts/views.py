from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from clinic.audit import write_audit
from clinic.models import Patient

from .models import Role, User
from .serializers import RegisterSerializer, UserSerializer


class LoginSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["email"] = user.email
        token["role"] = user.role
        token["branch_id"] = str(user.branch_id) if user.branch_id else None
        return token

    def validate(self, attrs):
        data = super().validate(attrs)
        if not self.user.is_active:
            from rest_framework.exceptions import PermissionDenied

            raise PermissionDenied("Account is inactive")
        data["user"] = UserSerializer(self.user).data
        return data


class LoginView(TokenObtainPairView):
    serializer_class = LoginSerializer


class RegisterView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        with transaction.atomic():
            user = User.objects.create_user(
                email=data["email"],
                password=data["password"],
                full_name=data["full_name"],
                role=Role.PATIENT,
            )
            year = timezone.now().year
            count = Patient.objects.filter(health_id__startswith=f"PT-{year}-").count() + 1
            patient = Patient.objects.create(
                user=user,
                health_id=f"PT-{year}-{count:04d}",
                full_name=data["full_name"],
                phone=data["phone"],
                date_of_birth=data.get("date_of_birth"),
                gender=data.get("gender", ""),
                blood_group=data.get("blood_group", ""),
            )
            write_audit(request, "PATIENT_REGISTERED", "patients", patient.id,
                        new_value={"health_id": patient.health_id})
        tokens = LoginSerializer.get_token(user)
        return Response(
            {
                "access": str(tokens.access_token),
                "refresh": str(tokens),
                "user": UserSerializer(user).data,
                "health_id": patient.health_id,
            },
            status=status.HTTP_201_CREATED,
        )


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)
