import logging

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from routing.serializers import RoutePlanRequestSerializer, RoutePlanResponseSerializer
from routing.services.route_planner import RoutePlanningError, plan_route

logger = logging.getLogger(__name__)


class RoutePlanView(APIView):
    def post(self, request):
        serializer = RoutePlanRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            planned = plan_route(
                start=serializer.get_start(),
                finish=serializer.get_finish(),
                tank_range_miles=serializer.validated_data.get("tank_range_miles"),
                mpg=serializer.validated_data.get("mpg"),
                corridor_miles=serializer.validated_data.get("corridor_miles"),
            )
        except RoutePlanningError as exc:
            logger.info("Route planning failed: %s", exc)
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        response_serializer = RoutePlanResponseSerializer(planned)
        return Response(response_serializer.data, status=status.HTTP_200_OK)

    def get(self, request):
        serializer = RoutePlanRequestSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)

        try:
            planned = plan_route(
                start=serializer.get_start(),
                finish=serializer.get_finish(),
                tank_range_miles=serializer.validated_data.get("tank_range_miles"),
                mpg=serializer.validated_data.get("mpg"),
                corridor_miles=serializer.validated_data.get("corridor_miles"),
            )
        except RoutePlanningError as exc:
            logger.info("Route planning failed: %s", exc)
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        response_serializer = RoutePlanResponseSerializer(planned)
        return Response(response_serializer.data, status=status.HTTP_200_OK)
