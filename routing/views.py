import logging

from django.shortcuts import render
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from routing.serializers import RoutePlanRequestSerializer, RoutePlanResponseSerializer
from routing.services.route_planner import RoutePlanningError, plan_route

logger = logging.getLogger(__name__)


def _plan(data):
    serializer = RoutePlanRequestSerializer(data=data)
    serializer.is_valid(raise_exception=True)
    planned = plan_route(
        start=serializer.get_start(),
        finish=serializer.get_finish(),
        tank_range_miles=serializer.validated_data.get("tank_range_miles"),
        mpg=serializer.validated_data.get("mpg"),
        corridor_miles=serializer.validated_data.get("corridor_miles"),
    )
    return RoutePlanResponseSerializer(planned).data


def _error(exc):
    logger.info("Route planning failed: %s", exc)
    return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class RoutePlanView(APIView):
    def post(self, request):
        return self._respond(request.data)

    def get(self, request):
        return self._respond(request.query_params)

    def _respond(self, data):
        try:
            return Response(_plan(data))
        except RoutePlanningError as exc:
            return _error(exc)


class RouteMapView(APIView):
    def get(self, request):
        try:
            plan = _plan(request.query_params)
        except RoutePlanningError as exc:
            return _error(exc)
        return render(request, "routing/map.html", {"plan": plan})
