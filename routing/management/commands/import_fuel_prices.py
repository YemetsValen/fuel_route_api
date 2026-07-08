import csv

from django.core.management.base import BaseCommand
from django.conf import settings
from django.db import transaction

from routing.models import FuelStation
from routing.services.geocoding import geocode_city_state, load_geocode_cache, save_geocode_cache


class Command(BaseCommand):
    help = "Import the fuel price CSV into the database and geocode each station's city/state."

    def add_arguments(self, parser):
        parser.add_argument(
            "--csv-path",
            default=settings.FUEL_PRICES_CSV_PATH,
            help="Path to the fuel prices CSV file.",
        )
        parser.add_argument(
            "--skip-geocode",
            action="store_true",
            help="Load rows without geocoding.",
        )
        parser.add_argument(
            "--flush",
            action="store_true",
            help="Delete all existing FuelStation rows before importing.",
        )

    def handle(self, *args, **options):
        csv_path = options["csv_path"]
        skip_geocode = options["skip_geocode"]

        if options["flush"]:
            deleted, _ = FuelStation.objects.all().delete()
            self.stdout.write(self.style.WARNING(f"Deleted {deleted} existing FuelStation rows."))

        with open(csv_path, newline="", encoding="utf-8-sig") as fh:
            reader = list(csv.DictReader(fh))

        self.stdout.write(f"Read {len(reader)} rows from {csv_path}")

        geocode_cache = load_geocode_cache()
        unique_cities = sorted({(row["City"].strip(), row["State"].strip()) for row in reader})
        self.stdout.write(f"{len(unique_cities)} distinct (city, state) pairs to geocode.")

        city_state_to_latlon = {}
        if not skip_geocode:
            to_lookup = [cs for cs in unique_cities if f"{cs[0].upper()}|{cs[1].upper()}" not in geocode_cache]
            self.stdout.write(f"{len(unique_cities) - len(to_lookup)} already cached, "
                               f"{len(to_lookup)} require a fresh Nominatim lookup (~1/sec).")

            for i, (city, state) in enumerate(unique_cities, start=1):
                result = geocode_city_state(city, state, cache=geocode_cache)
                if result is not None:
                    city_state_to_latlon[(city, state)] = (result.latitude, result.longitude)
                if i % 25 == 0:
                    self.stdout.write(f"  geocoded {i}/{len(unique_cities)} ...")
                    save_geocode_cache(geocode_cache)

            save_geocode_cache(geocode_cache)
        else:
            self.stdout.write(self.style.WARNING("Skipping geocoding (--skip-geocode set)."))

        created = 0
        with transaction.atomic():
            FuelStation.objects.all().delete()
            batch = []
            for row in reader:
                city = row["City"].strip()
                state = row["State"].strip()
                latlon = city_state_to_latlon.get((city, state))
                batch.append(
                    FuelStation(
                        opis_id=int(row["OPIS Truckstop ID"]),
                        name=row["Truckstop Name"].strip(),
                        address=row["Address"].strip(),
                        city=city,
                        state=state,
                        rack_id=int(row["Rack ID"]) if row["Rack ID"] else None,
                        retail_price=row["Retail Price"],
                        latitude=latlon[0] if latlon else None,
                        longitude=latlon[1] if latlon else None,
                    )
                )
            FuelStation.objects.bulk_create(batch, batch_size=1000)
            created = len(batch)

        geocoded_count = FuelStation.objects.filter(latitude__isnull=False).count()
        self.stdout.write(
            self.style.SUCCESS(
                f"Imported {created} fuel stations ({geocoded_count} with coordinates, "
                f"{created - geocoded_count} could not be geocoded)."
            )
        )
