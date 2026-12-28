from django.contrib import admin

from .models import LabOrder, LabReport

admin.site.register([LabOrder, LabReport])
