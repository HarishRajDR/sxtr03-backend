import os
from datetime import datetime
from typing import Annotated, Literal

import fastf1
import pandas as pd
from dotenv import load_dotenv
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, model_validator
from pydantic_core import PydanticCustomError

load_dotenv()

os.makedirs("/tmp/fastf1", exist_ok=True)

fastf1.Cache.enable_cache("/tmp/fastf1")
fastf1.Cache.set_disabled()

DRIVERS_KEYS = [
    "DriverNumber",
    "DriverId",
    "FullName",
    "TeamName",
    "TeamColor",
    "ClassifiedPosition",
]

DRIVER_DETAILS_KEY = [
    "DriverNumber",
    "DriverId",
    "FullName",
    "TeamName",
    "TeamColor",
    "Position",
    "ClassifiedPosition",
    "GridPosition",
    "Status",
]

LAP_KEYS = [
    "DriverNumber",
    "Position",
    "LapNumber",
    "LapTime",
    "Sector1Time",
    "Sector2Time",
    "Sector3Time",
    "Compound",
    "TyreLife",
    "TrackStatus",
    "Deleted",
    "DeletedReason",
]

TELEMETRY_KEYS = [
    "RPM",
    "Speed",
    "nGear",
    "Throttle",
    "Brake",
    "DRS",
    "Distance",
    "Time",
]

# DRS value normalization
DRS_MAPPING = {
    0: "OFF",
    1: "OFF",
    2: "OFF",
    3: "OFF",
    8: "AVL",
    10: "ON",
    12: "ON",
    14: "ON",
}

origins = [
    "https://sxtr03.harishraj.in",
    "http://localhost:3000",
]

app = FastAPI()


app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def home():
    details = {
        "welcome": "This is SXTR//03",
        "description": "Backend for SXTR//03",
        "website": "https://sxtr03.harishraj.in",
        "author": "Harish Raj D R",
        "author-website": "https://www.harishraj.in",
        "email": "drharishrajdr@gmail.com",
    }

    return details


# Get the current year
current_year = datetime.now().year


class DriversParams(BaseModel):
    year: int = Field(ge=2018, le=current_year)
    round: str = Field()
    session: Literal[
        "Practice 1",
        "Practice 2",
        "Practice 3",
        "Sprint",
        "Sprint Shootout",
        "Sprint Qualifying",
        "Qualifying",
        "Race",
    ] = Field()


@app.get("/api/drivers")
def drivers(parameters: Annotated[DriversParams, Query()]):
    year = parameters.year
    round = parameters.round
    session = parameters.session

    loaded_session = fastf1.get_session(year, round, session)
    loaded_session.load(
        laps=True,
        telemetry=False,
        weather=False,
    )

    results = loaded_session.results[DRIVERS_KEYS].to_dict("records")

    for idx, driver in enumerate(results):
        driver_number = driver["DriverNumber"]
        laps = loaded_session.laps.pick_drivers(driver_number)[LAP_KEYS]

        # Replace NaT or NaN to null as they are not json compatible
        results[idx]["Laps"] = (
            laps.astype(object).where(pd.notna(laps), None).to_dict("records")
        )

    return {"data": results}


class TelemetryParams(DriversParams):
    driver1: str = Field()
    driver1Lap: int = Field()
    driver2: str | None = None
    driver2Lap: int | None = None

    @model_validator(mode="after")
    def validate_v3_v4(self):
        if self.driver2 is not None and self.driver2Lap is None:
            raise PydanticCustomError(
                "missing",
                "Field required",
            )
        return self


@app.get("/api/telemetry")
def telemetry(parameters: Annotated[TelemetryParams, Query()]):
    year = parameters.year
    round = parameters.round
    session = parameters.session

    driver1_telemetry_result = []

    driver1 = parameters.driver1
    driver1_lap = parameters.driver1Lap

    driver2 = parameters.driver2
    driver2_lap = parameters.driver2Lap

    loaded_session = fastf1.get_session(year, round, session)
    loaded_session.load(
        laps=True,
        telemetry=True,
        weather=False,
    )

    circuit_info = loaded_session.get_circuit_info()
    circuit_data = []

    event_data = fastf1.get_event(year, round)

    if circuit_info is not None:
        circuit_data = (
            circuit_info.corners.astype(object)
            .where(pd.notna(circuit_info.corners), None)
            .to_dict("records")
        )

    # Driver 1
    driver1_details = loaded_session.get_driver(driver1)

    driver1_lap_data = loaded_session.laps.pick_drivers(driver1).pick_laps(driver1_lap)

    driver1_car_data = driver1_lap_data.get_car_data().add_distance()

    # Converting Boolean to int True -> 1 and False -> 0 for easy plotting
    driver1_car_data["Brake"] = driver1_car_data["Brake"].astype(int)

    # Normalize DRS values
    driver1_car_data["DRS"] = driver1_car_data["DRS"].map(DRS_MAPPING)

    driver1_telemetry = driver1_car_data[TELEMETRY_KEYS]

    driver1_telemetry_result = (
        driver1_car_data.astype(object)
        .where(pd.notna(driver1_car_data), None)[TELEMETRY_KEYS]
        .add_prefix("d1")
        .to_dict("records")
    )

    if driver2 is not None and driver2_lap is not None:
        driver2_details = loaded_session.get_driver(driver2)

        driver2_lap_data = loaded_session.laps.pick_drivers(driver2).pick_laps(
            driver2_lap
        )

        driver2_car_data = driver2_lap_data.get_car_data().add_distance()

        # Converting Boolean to int True -> 1 and False -> 0 for easy plotting
        driver2_car_data["Brake"] = driver2_car_data["Brake"].astype(int)

        # Normalize DRS values
        driver2_car_data["DRS"] = driver2_car_data["DRS"].map(DRS_MAPPING)

        driver2_telemetry = driver2_car_data[TELEMETRY_KEYS]

        combined_telemetry = pd.concat(
            [
                driver1_telemetry.add_prefix("d1"),
                driver2_telemetry.add_prefix("d2"),
            ],
            axis=1,
        )

        telemetry_result = (
            combined_telemetry.astype(object)
            .where(pd.notna(combined_telemetry), None)
            .to_dict("records")
        )

        return {
            "EventDetails": event_data.to_dict(),
            "Driver1Details": driver1_details[DRIVER_DETAILS_KEY].to_dict(),
            "Driver1LapDetails": driver1_lap_data.to_dict("records")[0],
            "Driver2Details": driver2_details[DRIVER_DETAILS_KEY].to_dict(),
            "Driver2LapDetails": driver2_lap_data.to_dict("records")[0],
            "TelemetryData": telemetry_result,
            "CornerData": circuit_data,
        }

    return {
        "EventDetails": event_data.to_dict(),
        "Driver1Details": driver1_details[DRIVER_DETAILS_KEY].to_dict(),
        "Driver1LapDetails": driver1_lap_data.to_dict("records")[0],
        "TelemetryData": driver1_telemetry_result,
        "CornerData": circuit_data,
    }
