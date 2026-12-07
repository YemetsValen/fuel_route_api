from rest_framework import serializers

from routing.services import geo_utils

# About 50 m: the line looks the same on a map, and the response is ~17x smaller than OSRM's full geometry.
ROUTE_GEOMETRY_TOLERANCE_MILES = 0.03


class RoutePlanRequestSerializer(serializers.Serializer):
    start = serializers.CharField(required=False, allow_blank=False)
    finish = serializers.CharField(required=False, allow_blank=False)

    start_lat = serializers.FloatField(required=False)
    start_lng = serializers.FloatField(required=False)
    finish_lat = serializers.FloatField(required=False)
    finish_lng = serializers.FloatField(required=False)

    tank_range_miles = serializers.FloatField(required=False, min_value=1)
    mpg = serializers.FloatField(required=False, min_value=0.1)
    corridor_miles = serializers.FloatField(required=False, min_value=0.1)

    def validate(self, attrs):
        has_start = "start" in attrs or ("start_lat" in attrs and "start_lng" in attrs)
        has_finish = "finish" in attrs or ("finish_lat" in attrs and "finish_lng" in attrs)
        if not has_start:
            raise serializers.ValidationError(
                "Provide either 'start' (address) or both 'start_lat' and 'start_lng'."
            )
        if not has_finish:
            raise serializers.ValidationError(
                "Provide either 'finish' (address) or both 'finish_lat' and 'finish_lng'."
            )
        return attrs

    def get_start(self):
        data = self.validated_data
        if "start_lat" in data and "start_lng" in data:
            return (data["start_lat"], data["start_lng"])
        return data["start"]

    def get_finish(self):
        data = self.validated_data
        if "finish_lat" in data and "finish_lng" in data:
            return (data["finish_lat"], data["finish_lng"])
        return data["finish"]


class FuelStopSerializer(serializers.Serializer):
    station_id = serializers.IntegerField(source="station.id")
    name = serializers.CharField(source="station.name")
    address = serializers.CharField(source="station.address")
    city = serializers.CharField(source="station.city")
    state = serializers.CharField(source="station.state")
    price_per_gallon = serializers.FloatField(source="station.price_per_gallon")
    latitude = serializers.FloatField(source="station.latitude")
    longitude = serializers.FloatField(source="station.longitude")
    mile_marker = serializers.SerializerMethodField()
    gallons_purchased = serializers.SerializerMethodField()
    cost = serializers.SerializerMethodField()

    def get_mile_marker(self, obj):
        return round(obj.mile_marker, 2)

    def get_gallons_purchased(self, obj):
        return round(obj.gallons_purchased, 3)

    def get_cost(self, obj):
        return round(obj.cost, 2)


class RoutePlanResponseSerializer(serializers.Serializer):
    start = serializers.SerializerMethodField()
    finish = serializers.SerializerMethodField()
    start_address = serializers.CharField(allow_null=True)
    finish_address = serializers.CharField(allow_null=True)
    total_distance_miles = serializers.SerializerMethodField()
    total_duration_hours = serializers.SerializerMethodField()
    vehicle_mpg = serializers.FloatField()
    tank_range_miles = serializers.FloatField()
    total_gallons = serializers.SerializerMethodField()
    total_fuel_cost_usd = serializers.SerializerMethodField()
    fuel_stops = FuelStopSerializer(source="fuel_plan.stops", many=True)
    route_geometry = serializers.SerializerMethodField()

    def get_start(self, obj):
        return {"latitude": obj.start[0], "longitude": obj.start[1]}

    def get_finish(self, obj):
        return {"latitude": obj.finish[0], "longitude": obj.finish[1]}

    def get_total_distance_miles(self, obj):
        return round(obj.route.distance_miles, 2)

    def get_total_duration_hours(self, obj):
        return round(obj.route.duration_seconds / 3600, 2)

    def get_total_gallons(self, obj):
        return round(obj.fuel_plan.total_gallons, 3)

    def get_total_fuel_cost_usd(self, obj):
        return round(obj.fuel_plan.total_cost, 2)

    def get_route_geometry(self, obj):
        points = geo_utils.simplify(obj.route.geometry, ROUTE_GEOMETRY_TOLERANCE_MILES)
        return [[round(lon, 5), round(lat, 5)] for lat, lon in points]
