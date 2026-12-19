from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

from claims import accounts, master_data, views, wmos
from claims.login_throttle import ThrottledLoginView
from claims.lookups import suggestions
from claims.preferences import save_field_color
from claims.upload_progress import upload_progress

urlpatterns = [
    path('admin/', admin.site.urls),
    path('accounts/login/', ThrottledLoginView.as_view(), name='login'),
    path('accounts/', include('django.contrib.auth.urls')),
    path('', RedirectView.as_view(pattern_name='claim_list', permanent=False), name='home'),

    path('preferences/field-color/', save_field_color, name='save_field_color'),

    path('claims/', views.claim_list, name='claim_list'),
    path('claims/new/', views.claim_edit, name='claim_new'),
    path('claims/<int:pk>/', views.claim_edit, name='claim_edit'),
    path('claims/<int:pk>/status/', views.claim_status, name='claim_status'),
    path('claims/document-reservation/', views.document_reservation, name='document_reservation'),
    path('claims/find-document/', views.find_document, name='find_document'),
    path('claims/suggestions/', suggestions, name='claim_suggestions'),
    path('claims/wmos-lookup/', wmos.lookup, name='wmos_lookup'),

    path('claims/print/', views.print_center, name='print_center'),
    path('claims/<int:pk>/print/', views.print_document, name='print_document'),
    path('claims/export/', views.export_csv, name='export_csv'),
    path('claims/<int:pk>/export/', views.export_csv, name='claim_export'),
    path('claims/export/excel/', views.export_excel, name='export_excel'),
    path('claims/<int:pk>/export/excel/', views.export_excel, name='claim_export_excel'),

    path('manage/master-data/', master_data.manage_master_data, name='master_data'),
    path('manage/master-data/wmos/', wmos.upload_report, name='wmos_upload'),
    path('manage/master-data/wmos/clear/', wmos.clear_report, name='wmos_clear'),
    path('manage/master-data/progress/<uuid:upload_id>/', upload_progress, name='upload_progress'),
    path('manage/accounts/', accounts.account_list, name='account_list'),
    path('manage/accounts/new/', accounts.account_edit, name='account_new'),
    path('manage/accounts/<int:pk>/', accounts.account_edit, name='account_edit'),
]
