from django.urls import path

from . import views

urlpatterns = [
    path("", views.DashboardView.as_view(), name="dashboard"),
    path("sessions/create/", views.SessionCreateView.as_view(), name="session_create"),
    path("sessions/<int:pk>/", views.SessionDetailView.as_view(), name="session_detail"),
    path("sessions/<int:pk>/delete/", views.SessionDeleteView.as_view(), name="session_delete"),
    path("sessions/<int:pk>/export/", views.SessionExportCsvView.as_view(), name="session_export"),

    path("monitor/", views.MonitorView.as_view(), name="monitor"),
    path("monitor/<int:pk>/", views.MonitorView.as_view(), name="monitor_session"),

    path("persons/", views.PersonsView.as_view(), name="persons"),
    path("persons/<int:pk>/enroll/", views.PersonEnrollView.as_view(), name="person_enroll"),
    path("persons/<int:pk>/delete/", views.PersonDeleteView.as_view(), name="person_delete"),
    path("groups/", views.GroupsRoomsView.as_view(), name="groups"),

    path("api/sessions/<int:pk>/state/", views.MonitorApiStateView.as_view(), name="api_session_state"),
    path("api/sessions/<int:pk>/presence/", views.MonitorApiPresenceView.as_view(), name="api_session_presence"),
    path("api/sessions/<int:pk>/events/", views.MonitorApiEventView.as_view(), name="api_session_events"),
    path("api/persons/quick-enroll/", views.QuickEnrollApiView.as_view(), name="api_quick_enroll"),
]
