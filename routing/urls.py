from django.urls import path

from routing.views import RouteMapView, RoutePlanView

urlpatterns = [
    path("route-plan/", RoutePlanView.as_view(), name="route-plan"),
    path("route-plan/map/", RouteMapView.as_view(), name="route-map"),
]
