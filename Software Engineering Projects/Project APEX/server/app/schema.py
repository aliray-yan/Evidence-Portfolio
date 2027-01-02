"""Canonical boundary types. Export these as contracts/telemetry.schema.json."""
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION = "1.2"
# Every schema version stays readable, tied to the build and physics model that produced it.
PRODUCERS = {"1.0": ("0.1.0", "bicycle-0.1"), "1.1": ("0.2.0", "four-wheel-0.2"), "1.2": ("0.3.0", "four-wheel-0.3")}
MAX_BATCH = 64
CHANNELS = {
    "speed_mps": {"unit": "m/s", "provenance": "physics_derived", "label": "Speed"},
    "rpm": {"unit": "rev/min", "provenance": "model_estimated", "label": "Engine speed"},
    "gear": {"unit": "1", "provenance": "model_estimated", "label": "Gear (-1 is reverse)"},
    "throttle": {"unit": "1", "provenance": "system_measured", "label": "Throttle input"},
    "brake": {"unit": "1", "provenance": "system_measured", "label": "Brake input"},
    "steering": {"unit": "1", "provenance": "system_measured", "label": "Steering input"},
    "position_x_m": {"unit": "m", "provenance": "physics_derived", "label": "World X"},
    "position_z_m": {"unit": "m", "provenance": "physics_derived", "label": "World Z"},
    "heading_rad": {"unit": "rad", "provenance": "physics_derived", "label": "Heading"},
    "client_queue_depth": {"unit": "samples", "provenance": "system_measured", "label": "Client queue"},
    "client_dropped_samples": {"unit": "samples", "provenance": "system_measured", "label": "Client dropped samples"},
}


class BoundaryModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class SessionCreate(BoundaryModel):
    schema_version: Literal["1.0", "1.1", "1.2"]
    session_id: UUID
    vehicle_id: Literal["apex-greybox-01"]
    producer_version: Literal["0.1.0", "0.2.0", "0.3.0"]
    physics_model_version: Literal["bicycle-0.1", "four-wheel-0.2", "four-wheel-0.3"]
    track_id: Literal["apex-loop-01"]

    @model_validator(mode="after")
    def coherent_version(self):
        if (self.producer_version, self.physics_model_version) != PRODUCERS[self.schema_version]:
            raise ValueError("Producer and physics model must match schema version")
        return self


class Sample(BoundaryModel):
    sequence: int = Field(ge=0, le=2**31 - 1, strict=True)
    simulation_time_us: int = Field(ge=0, le=86_400_000_000, strict=True)
    speed_mps: float = Field(ge=0, le=120, strict=True)
    rpm: float = Field(ge=0, le=20_000, strict=True)
    gear: int = Field(ge=1, le=6, strict=True)
    throttle: float = Field(ge=0, le=1, strict=True)
    brake: float = Field(ge=0, le=1, strict=True)
    steering: float = Field(ge=-1, le=1, strict=True)
    position_x_m: float = Field(ge=-100_000, le=100_000, strict=True)
    position_z_m: float = Field(ge=-100_000, le=100_000, strict=True)
    heading_rad: float = Field(ge=-3.142, le=3.142, strict=True)
    client_queue_depth: int = Field(ge=0, le=600, strict=True)
    client_dropped_samples: int = Field(ge=0, le=2**31 - 1, strict=True)


def channel(unit, label, lo, hi, provenance="model_estimated"):
    return Field(ge=lo, le=hi, strict=True, json_schema_extra={"unit": unit, "provenance": provenance, "label": label})


class Wheel(BoundaryModel):
    contact: bool = Field(strict=True)
    surface: Literal["asphalt", "curb", "grass", "air"]
    compression_m: float = channel("m", "Suspension compression", 0, 0.24)
    normal_load_n: float = channel("N", "Normal load", 0, 16000)
    angular_speed_rad_s: float = channel("rad/s", "Wheel speed", -600, 600, "physics_derived")
    slip_ratio: float = channel("1", "Longitudinal slip", -100, 100)
    slip_angle_rad: float = channel("rad", "Lateral slip angle", -1.571, 1.571)
    longitudinal_force_n: float = channel("N", "Longitudinal tyre force", -25000, 25000)
    lateral_force_n: float = channel("N", "Lateral tyre force", -25000, 25000)
    grip_coefficient: float = channel("1", "Effective grip", 0, 2)
    tyre_temp_c: float = channel("°C", "Tyre temperature estimate", 22, 180)
    brake_temp_c: float = channel("°C", "Brake temperature estimate", 22, 1000)
    wear: float = channel("1", "Tyre wear estimate", 0, 1)
    drive_torque_nm: float = channel("N·m", "Drive torque", 0, 2000)
    brake_torque_nm: float = channel("N·m", "Applied brake torque", 0, 1000)


class Wheels(BoundaryModel):
    fl: Wheel
    fr: Wheel
    rl: Wheel
    rr: Wheel


class Dynamics(BoundaryModel):
    position_y_m: float = channel("m", "Chassis height", -1000, 1000, "physics_derived")
    velocity_x_mps: float = channel("m/s", "World velocity X", -120, 120, "physics_derived")
    velocity_y_mps: float = channel("m/s", "World velocity Y", -120, 120, "physics_derived")
    velocity_z_mps: float = channel("m/s", "World velocity Z", -120, 120, "physics_derived")
    yaw_rate_rad_s: float = channel("rad/s", "Yaw rate", -20, 20, "physics_derived")
    pitch_rad: float = channel("rad", "Pitch", -0.45, 0.45, "physics_derived")
    roll_rad: float = channel("rad", "Roll", -0.45, 0.45, "physics_derived")
    longitudinal_accel_mps2: float = channel("m/s²", "Longitudinal acceleration", -200, 200, "physics_derived")
    lateral_accel_mps2: float = channel("m/s²", "Lateral acceleration", -200, 200, "physics_derived")
    drag_n: float = channel("N", "Aerodynamic drag", 0, 10000)
    downforce_n: float = channel("N", "Aerodynamic downforce", 0, 12000)
    shift_remaining_s: float = channel("s", "Gear change remaining", 0, 0.25)
    wheels: Wheels
    contact_count: int = channel("wheels", "Ground contacts", 0, 4, "physics_derived")
    on_track: bool = Field(strict=True)
    track_progress_m: float = channel("m", "Track progress", 0, 1000, "physics_derived")
    lap: int = channel("1", "Current lap", 1, 100000, "system_measured")
    lap_valid: bool = Field(strict=True)
    lap_elapsed_us: int = channel("µs", "Lap elapsed", 0, 86_400_000_000, "system_measured")
    last_lap_us: int = channel("µs", "Last completed lap", 0, 86_400_000_000, "system_measured")
    last_lap_valid: bool = Field(strict=True)
    sector: int = channel("1", "Current sector", 1, 3, "system_measured")
    last_sector_us: int = channel("µs", "Last sector", 0, 86_400_000_000, "system_measured")
    lap_events: int = channel("events", "Lap crossings", 0, 2**31 - 1, "system_measured")
    sector_events: int = channel("events", "Sector crossings", 0, 2**31 - 1, "system_measured")
    offtrack_events: int = channel("events", "Off-track entries", 0, 2**31 - 1, "system_measured")
    spin_events: int = channel("events", "Large yaw / sideslip entries", 0, 2**31 - 1, "system_measured")
    solver_warnings: int = channel("events", "Solver limit interventions", 0, 2**31 - 1, "system_measured")
    physics_step_ms: float = channel("ms", "Physics step duration", 0, 3600000, "system_measured")
    frame_ms: float = channel("ms", "Render interval", 0, 3600000, "system_measured")
    slow_frames: int = channel("frames", "Render intervals above 33.3 ms", 0, 2**31 - 1, "system_measured")
    physics_overruns: int = channel("steps", "Physics steps above 16.7 ms", 0, 2**31 - 1, "system_measured")

    @model_validator(mode="after")
    def contact_consistency(self):
        if self.contact_count != sum(getattr(self.wheels, name).contact for name in Wheels.model_fields):
            raise ValueError("Contact count disagrees with wheel states")
        for name in Wheels.model_fields:
            wheel = getattr(self.wheels, name)
            if not wheel.contact and (wheel.normal_load_n != 0 or wheel.compression_m != 0 or wheel.surface != "air"):
                raise ValueError("Airborne wheel must have zero support and air surface")
        return self


class PhysicsSample(Sample):
    dynamics: Dynamics


class DriveWheel(Wheel):
    drive_torque_nm: float = channel("N·m", "Drive torque", -2000, 2000)


class DriveWheels(Wheels):
    fl: DriveWheel
    fr: DriveWheel
    rl: DriveWheel
    rr: DriveWheel


class DriveDynamics(Dynamics):
    """Schema 1.2: reverse gear, barrier contact, driving aids and longer circuits."""
    wheels: DriveWheels
    track_progress_m: float = channel("m", "Track progress", 0, 100_000, "physics_derived")
    collision_events: int = channel("events", "Barrier impacts", 0, 2**31 - 1, "system_measured")
    last_collision_mps: float = channel("m/s", "Last impact speed", 0, 200, "physics_derived")
    recoveries: int = channel("events", "Returns to track", 0, 2**31 - 1, "system_measured")
    aids_enabled: bool = Field(strict=True)
    abs_active: bool = Field(strict=True)
    tc_active: bool = Field(strict=True)


class DriveSample(Sample):
    gear: Literal[-1, 1, 2, 3, 4, 5, 6]
    dynamics: DriveDynamics


SAMPLES = {"1.0": Sample, "1.1": PhysicsSample, "1.2": DriveSample}

for prefix, definition in [("dynamics", DriveDynamics), *[(f"dynamics.wheels.{name}", DriveWheel) for name in Wheels.model_fields]]:
    for name, field in definition.model_fields.items():
        if field.json_schema_extra:
            CHANNELS[f"{prefix}.{name}"] = dict(field.json_schema_extra)
        elif field.annotation is bool or name == "surface":
            CHANNELS[f"{prefix}.{name}"] = {"unit": "boolean" if field.annotation is bool else "category", "label": name.replace("_", " ").capitalize(), "provenance": "physics_derived" if name in ("contact", "surface", "on_track") else "system_measured"}


def batch_schema(schema):
    # Same order as the union in Batch.samples: newest first.
    references = dict(zip(reversed(SAMPLES), schema["properties"]["samples"]["items"]["anyOf"], strict=True))
    schema["allOf"] = [{
        "if": {"properties": {"schema_version": {"const": version}}, "required": ["schema_version"]},
        "then": {"properties": {"samples": {"items": references[version]}}},
    } for version in SAMPLES]


class Batch(BoundaryModel):
    model_config = ConfigDict(json_schema_extra=batch_schema)
    schema_version: Literal["1.0", "1.1", "1.2"]
    type: Literal["telemetry_batch"]
    session_id: UUID
    samples: list[DriveSample | PhysicsSample | Sample] = Field(min_length=1, max_length=MAX_BATCH)

    @model_validator(mode="after")
    def ordered(self):
        if any(type(sample) is not SAMPLES[self.schema_version] for sample in self.samples):
            raise ValueError("Every sample must match the batch schema version")
        for previous, current in zip(self.samples, self.samples[1:]):
            if current.sequence <= previous.sequence or current.simulation_time_us <= previous.simulation_time_us:
                raise ValueError("Samples must increase in sequence and simulation time within each batch")
        return self
