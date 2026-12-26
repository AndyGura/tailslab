"""
NFS Hot Pursuit 2 PC car spec files (`Cars/<car>/*.ini`, `Cars/*.ini`, `audio/sfx/cartable.viv`), typed INI files
(`resources/eac/ini.py`) with every key the shipped files have and every key NFSHP2.exe reads.

The key descriptions say what NFSHP2.exe does with each value, read from its code (nfs-web `decomp/nfs6`, the names
there) and partly checked by running that code in an emulator (the reports in nfs-web
`decomp/nfs6/port-work/car-specs/verify/`). A key "not read" has no string in the executable, or is read only in other
sections. A missing key keeps the default the game set before reading it. "Required": a missing key logs an error, the
later required keys of its section and the later sections are not read, and the car loads with what was read.
"""

from library.read_blocks import REMAINING, ArrayBlock, DeclarativeCompoundBlock, IntegerBlock, UTF8Block
from library.read_blocks.misc.value_validators import Eq
from resources.eac.ini import (
    IniArray,
    IniFile,
    IniFloat,
    IniGroupSection,
    IniInt,
    IniSection,
    IniSectionGroup,
    IniString,
    ini_fields_class,
)

_REQ = ' Required.'
_DISPLAYNAME = "the car's display name comes from Cars.ini"


def _k(name, block, text):
    return (name, block, {'description': text})


def _not_read(name, block=None, why=None):
    return _k(name, block or IniString(), f'Not read by the game ({why}).' if why else 'Not read by the game.')


def _section(field, section, keys, text):
    return (field, IniSection(section, keys, text), {'description': text})


# ---------------------------------------------------------------------------------------------------------------------
# car.ini, car_hp.ini, car_cop.ini, carracer.ini
# ---------------------------------------------------------------------------------------------------------------------

_CAR_BASIC_KEYS = [
    _k(
        'Mass',
        IniFloat(unit='kg'),
        'Car mass, kg. Each brake section adds 8 kg and each tyre section 12 kg, so the game simulates Mass + 40 kg: '
        "the accelerations, the inertia and the wheel loads use it. Mass x 0.1 + 40 kg is unsprung; the body's lean "
        'uses the rest (Mass x 0.9).' + _REQ,
    ),
    _not_read('PercentUnsprungMass', IniFloat()),
    _k(
        'BodyShape',
        IniInt(),
        "Body shape code. It picks the pitch and roll inertia factors of the body's box (bounds.ini): 1, 3, 7: 0.60 / "
        "0.70; 4, 5: 0.65 / 0.85; 6: 0.65 / 0.80; any other: 0.83 / 0.84, and the air drag of the box's sides in the "
        "air. It also changes the collision box's shape (0 and 3 leave it a box). Shipped: 0, 1, 3, 4, 6." + _REQ,
    ),
    _k(
        'WheelBase',
        IniFloat(unit='m'),
        'Distance between the front and rear axles, m. With TurningCircleRadius it sets the full steering lock; it '
        'also sets the pitch limits and the weight transfer under acceleration and braking.' + _REQ,
    ),
    _k(
        'FrontTrackWidth',
        IniFloat(unit='m'),
        'Distance between the front wheels, m. Also the frontal area for the air drag (VehicleHeight x FrontTrackWidth '
        "x 0.8), the inner front wheel's extra steering angle and the front sideways load transfer." + _REQ,
    ),
    _k(
        'RearTrackWidth',
        IniFloat(unit='m'),
        'Distance between the rear wheels, m. Also the rear sideways load transfer, and the slip angles of all four '
        'wheels (FrontTrackWidth is not used there).' + _REQ,
    ),
    _k(
        'VehicleHeight',
        IniFloat(unit='m'),
        'Body height, m. Only sets the frontal area for the air drag: VehicleHeight x FrontTrackWidth x 0.8.' + _REQ,
    ),
    _k(
        'HeightOfGravity',
        IniFloat(unit='m'),
        'Height of the centre of gravity, m. 0.909 x this is the lever of the weight transfer under acceleration and '
        'braking and of the tyre forces that lean the body; the sideways load transfer uses 0.909 x this - 0.8 x the '
        "axle's tyre radius (at least 0), and only above 6 m/s and 0.02 g. A higher centre also softens the body's "
        'roll and pitch springs.' + _REQ,
    ),
    _k(
        'RearSlideFactor',
        IniFloat(default=0.85),
        'Sideways slide damping, a driving aid: each physics step (1/30 s) removes value / 30 of the sideways speed, '
        'outside the tyre model. Only above 6 m/s, with 3 or 4 wheels on the ground, while the steering and the '
        'sideways speed have opposite signs, and most likely only on computer-driven cars. Default 0.85. Shipped: 0 in '
        'car.ini / car_hp.ini, 1.85..6.48 in carracer.ini, 0..7.34 in car_cop.ini.',
    ),
    _k(
        'FrontGripBias',
        IniFloat(),
        "Front axle's share of the car's weight, 0..1: the centre of gravity is (1 - value) x WheelBase behind the "
        'front axle. On a level road each front wheel starts with a load of (Mass + 40) x 9.81 x value / 2 and each '
        'rear one (Mass + 40) x 9.81 x (1 - value) / 2, at any speed, before load transfer and aerodynamics.' + _REQ,
    ),
    _k(
        'AISpeedFactor',
        IniFloat(default=1.0),
        'Speed factor of a computer driver, 0..1 (clamped), lowered on ground less grippy than paved road. A target '
        'speed v up to SpeedGovernor is multiplied by 1 - (1 - v / SpeedGovernor) x (1 - value): slow targets slow '
        'down most, SpeedGovernor itself not at all; no effect when SpeedGovernor is 0. Default 1.0. Shipped: 0..0.97 '
        'in carracer.ini.',
    ),
    _k(
        'AeroDragCoefficient',
        IniFloat(),
        'Air drag coefficient (Cd): drag = 0.601 x Cd x frontal area x speed^2, the frontal area VehicleHeight x '
        'FrontTrackWidth x 0.8. Each tyre section wider than 215 mm adds min((width - 215) x 0.00004, 0.005) to it. '
        "Also sets the automatic gearbox's shift points, and the body's drag in the air." + _REQ,
    ),
    _k(
        'AeroFrontDownforceCoefficient',
        IniFloat(unit='kg per m/s'),
        'Front downforce: each front wheel gets value x speed x 9.81 x 0.5 N, linear in speed (not squared). In the '
        'air both axles push the body down (when exactly: not traced).' + _REQ,
    ),
    _k(
        'AeroRearDownforceCoefficient',
        IniFloat(unit='kg per m/s'),
        'Rear downforce: each rear wheel gets value x speed x 9.81 x 0.5 N, linear in speed.' + _REQ,
    ),
    _k(
        'BodyLiftCoefficient',
        IniFloat(),
        'Lift coefficient: with all four wheels on the ground each wheel load changes by -0.601 x value x frontal area '
        'x speed^2 / 4 (never below 0). Positive values take load off the wheels (less grip), negative ones add it; '
        'no force on the body itself. Shipped: -3..0.' + _REQ,
    ),
    _k(
        'UnderBodyDragCoefficient',
        IniFloat(default=1.1),
        'Air drag of the floor while the car falls with no wheel on the ground: an upward force of 0.601 x value x '
        "the vertical speed^2 x the body box's floor area. Default 1.1.",
    ),
    _k(
        'SpeedGovernor',
        IniFloat(default=0.0, unit='m/s'),
        'Top speed limit, m/s; 0 = none. At or above it the engine gives no drive (engine braking stays); a negative '
        'value leaves the car without drive. Computer drivers cap their target speed at it, and AISpeedFactor needs '
        "it. Default 0. Shipped: 0 in car.ini but elise 55.88 and m5 69.30; the racers' top speeds in carracer.ini "
        '(55.88..107.29).',
    ),
    _k(
        'TurningCircleRadius',
        IniFloat(unit='m'),
        "Turning radius, m: the outer front wheel's full lock is atan(WheelBase / radius); the inner one turns more, "
        'atan(WheelBase / (radius - FrontTrackWidth)).' + _REQ,
    ),
    _k(
        'TurninRamp',
        IniFloat(),
        'Steering speed: per physics step (1/30 s) the steering moves towards the input by at most value / 128 of '
        "full lock, while it is at the centre or on the input's side." + _REQ,
    ),
    _k(
        'TurnoutRamp',
        IniFloat(),
        'Steering speed back to the centre: the same step limit while the steering is on the other side of the centre '
        'from the input, or the input is released.' + _REQ,
    ),
    _k(
        'BaseDampingVelocity',
        IniFloat(default=8.9406, unit='m/s'),
        'Speed where the speed-sensitive steering starts, m/s. Above it a part of the input gives less lock, and full '
        'input gives DampingLimit of full lock from BaseDampingVelocity + RangeDampingVelocity on; in a slide the '
        "limit still lets the steering reach the rear wheels' slip angle (counter-steer). Default 8.9406 (20 mph).",
    ),
    _k(
        'RangeDampingVelocity',
        IniFloat(default=22.3515, unit='m/s'),
        'Speed range over which the steering limit comes in, m/s (see BaseDampingVelocity). Default 22.3515 (50 mph).',
    ),
    _k(
        'DampingLimit',
        IniFloat(default=1.0),
        'Steering left at full input above BaseDampingVelocity + RangeDampingVelocity, fraction of full lock. Default '
        '1.0.',
    ),
    _not_read('DampeningLimit', IniFloat(), 'a misspelling of DampingLimit'),
    _not_read('AllWheelSteering', IniInt(), 'the rear wheels never steer'),
    _not_read('PowerSteering', IniInt()),
    _k(
        'FrontDriveRatio',
        IniFloat(),
        "Front axle's share of the drive torque, used only when all four wheels are driven (front wheels only: 1, rear "
        'only: 0): each front wheel gets value / 2, each rear one (1 - value) / 2. With any front share, a rear '
        "wheel's drive force above its friction (the sliding one once its slip ratio reaches 1) moves to the front "
        "wheel on the same side, up to that wheel's unused friction." + _REQ,
    ),
    _k(
        'driveWheels',
        IniArray(IniInt(), 4, 'driveWheels_%d'),
        'Driven wheels, 0 / 1 each: 0 and 1 front, 2 and 3 rear, 1 and 2 on the same side (most likely 0 front left, 1 '
        'front right, 2 rear right, 3 rear left: not traced); all 0: the rear wheels. They decide which wheels are '
        "driven and whether FrontDriveRatio is used; the split between the axles is FrontDriveRatio's. Each key "
        'required.',
    ),
    _k(
        'YawInertiaFactor',
        IniFloat(default=1.0),
        "Scale of the yaw inertia, 0.3..2 (clamped): (length^2 + width^2) of the body's box x mass x 0.2 x value. "
        'Default 1.0.',
    ),
    _k(
        'FrontRollStiffness',
        IniFloat(unit='N m/deg'),
        'Front roll stiffness, N m per degree. Front + rear (less a HeightOfGravity term) is the roll spring of the '
        "body's lean, 2 x this its pitch spring while the pitch angle is below 0 (as under braking); stiffer leans "
        "less. Unlike a real car, the lean's weight shift gives the front wheels the rear stiffness's share and the "
        "rear wheels the front's: a stiffer front shifts more weight at the rear axle." + _REQ,
    ),
    _k(
        'RearRollStiffness',
        IniFloat(unit='N m/deg'),
        'Rear roll stiffness, N m per degree (see FrontRollStiffness): 2 x this is the pitch spring while the pitch '
        "angle is 0 or above (as under acceleration), and its share of the lean's weight shift goes to the front "
        'wheels.' + _REQ,
    ),
    _k(
        'AntiDive',
        IniFloat(),
        'Read, then overwritten by FrontAntiRoll: its value is never used.' + _REQ,
    ),
    _k(
        'AntiSquat',
        IniFloat(),
        'Read, then overwritten by RearAntiRoll: its value is never used.' + _REQ,
    ),
    _k(
        'FrontAntiRoll',
        IniFloat(default=0.0),
        "Despite its name, anti-dive: while the forward acceleration is negative (braking), the tyre forces' pitch "
        'torque on the body is scaled by 1 - value (clamped 0..1). Default 0.',
    ),
    _k(
        'RearAntiRoll',
        IniFloat(default=0.0),
        "Despite its name, anti-squat: while the forward acceleration is positive, the tyre forces' pitch torque on "
        'the body is scaled by 1 - value (clamped 0..1). Default 0.',
    ),
    _k(
        'Damper',
        IniFloat(),
        "Damping of the body's pitch and roll (most likely a damping ratio), the same front and rear." + _REQ,
    ),
    _k(
        'TravelFront',
        IniFloat(unit='m'),
        "Front suspension travel, m: limits the body's pitch one way to atan(TravelFront / WheelBase). The larger of "
        "both travels limits the roll (atan(travel / the body's width)) and is how far the wheels reach for the "
        'ground.' + _REQ,
    ),
    _k(
        'TravelRear',
        IniFloat(unit='m'),
        'Rear suspension travel, m: limits the pitch the other way (see TravelFront).' + _REQ,
    ),
    _not_read('MaterialType', IniInt()),
    _not_read('attach', IniInt(), 'read in the brake and tyre sections only'),
    _not_read('carIDX', IniInt()),
    _not_read('OpponentVolume', IniInt()),
    _not_read('Time0To60', IniFloat()),
    _not_read('TimeQuarterMile', IniFloat()),
    _not_read('TimeMile', IniFloat()),
    _not_read('RetractableLights', IniInt()),
    _not_read('MinTireSmokeForce', IniFloat()),
    _not_read('MinSkidMarkForce', IniFloat()),
    _not_read('MinSquealForce', IniFloat()),
    _not_read('MinTireSmokeForceFront', IniFloat()),
    _not_read('MinSkidMarkForceFront', IniFloat()),
    _not_read('MinTireSmokeForceRear', IniFloat()),
    _not_read('MinSkidMarkForceRear', IniFloat()),
    _not_read('MinSquealForceFront', IniFloat()),
    _not_read('MinSquealForceRear', IniFloat()),
    _not_read('MaxRenderTravelUp', IniFloat(), 'read in the tyre sections only'),
    _not_read('MaxRenderTravelDown', IniFloat(), 'read in the tyre sections only'),
]

_CAR_ENGINE_KEYS = [
    _k(
        'FlyWheelInertiaFactor',
        IniFloat(default=1.0),
        "Scale of the engine's inertia, 0.18077 x value kg m^2: higher, the engine's torque changes its revs more "
        'slowly. Default 1.0.',
    ),
    _not_read('mass', IniFloat(), "only [basic]'s Mass is read"),
    _k(
        'MinRPM',
        IniInt(unit='rpm'),
        'Lowest engine speed, rpm: the engine starts at it and never turns slower. With RedLine it sets the range of '
        'the engine sound. Missing: RedLine and dbAudio_1 are not read either.' + _REQ,
    ),
    _k(
        'RedLine',
        IniInt(unit='rpm'),
        "Highest engine speed, rpm (at most 12000). No drive force above the gear's road speed at the red line; the "
        'manual gearbox holds the driven wheels there and refuses a shift that would over-rev. Missing, or equal to '
        "MinRPM: the engine sound divides by zero (most likely the local players' engine sound; what happens then: not "
        'traced).' + _REQ,
    ),
    _k(
        'WarningLine',
        IniInt(unit='rpm'),
        'Warning rpm, at most RedLine; missing: RedLine x 7 / 8. No use of the value was found.',
    ),
    _k(
        'torqueCurve',
        IniArray(IniFloat(unit='N m'), 25, 'torqueCurve_%d'),
        'Full-throttle engine torque, N m: entry i at i x 500 rpm, linear in between, read up to RedLine. A missing '
        'entry is 0 (every shipped file stops at 23). After the last non-zero entry the game continues the curve '
        "downwards: each entry the previous x r, r squared every step, r the curve's last drop ratio (0.8 if it never "
        'drops).',
    ),
    _k(
        'dbAudio',
        IniArray(IniString(max_length=4), 6, 'dbAudio_%d'),
        'Engine sound code. Only dbAudio_1 is read (required, 3 characters, `NULL` = none) and no use of it was found: '
        'the engine sound comes from [audio] enginetype. Shipped: dbAudio_1 = snx in every file.',
    ),
    _not_read('attach', IniInt(), 'read in the brake and tyre sections only'),
    _not_read('basename'),
    _not_read('displayname', why=_DISPLAYNAME),
    _not_read('Bore', IniFloat()),
    _not_read('Stroke', IniFloat()),
    _not_read('Displacement', IniFloat()),
    _not_read('NumCylinders', IniInt()),
    _not_read('EngineBlockType', IniInt()),
    _not_read('MaterialType', IniInt()),
    _not_read('CompressionRatio', IniFloat()),
]

_CAR_TRANSMISSION_KEYS = [
    _not_read('Mass', IniFloat(), "only [basic]'s Mass is read"),
    _k(
        'NumberOfGears',
        IniInt(),
        'Number of gears with reverse and neutral, at most 8 (8 = R, N and 6 forward): gear 0 is reverse, 1 neutral. '
        "More than 8 overruns the game's 8-entry gear tables. Missing: no later [transmission] key is read." + _REQ,
    ),
    _k(
        'GearShiftDelay',
        IniInt(unit='steps'),
        'Shift time in physics steps (1/30 s), + 12 with the manual gearbox. No drive reaches the wheels while it '
        'counts down; with the manual gearbox the clutch then comes back in along a sine curve. Missing: no later '
        '[transmission] key is read.' + _REQ,
    ),
    _not_read(
        'Automatic',
        IniInt(),
        "every AI, police and traffic car has the automatic gearbox, a local player's car most likely the player's "
        'gearbox option',
    ),
    _k(
        'GearRatios',
        IniArray(IniFloat(), 8, 'GearRatios_%d'),
        "Gear ratios: 0 reverse, 1 neutral (no drive), 2 and up forward; a missing one is 0. A wheel's drive torque = "
        "engine torque x clutch x efficiency x ratio x its axle's final ratio x its drive share. Engine rpm per m/s = "
        'ratio x the larger final ratio x 60 / the rear tyre circumference (negative in reverse, 0 in neutral).',
    ),
    _k(
        'GearEfficiency',
        IniArray(IniFloat(default=1.0), 8, 'GearEfficiency_%d'),
        'Efficiency of each gear, 0..1 (clamped): scales the drive force; x 0.97 with the automatic gearbox. Default '
        '1.',
    ),
    _k(
        'TorqueConverterRatio',
        IniFloat(default=0.0),
        'Read, but nothing in the game uses the value. Default 0.',
    ),
    _k(
        'TorqueConverterMaxRPM',
        IniInt(default=0),
        'Read, but nothing in the game uses the value. Default 0.',
    ),
    _k(
        'GearShiftPointCoefficient',
        IniFloat(default=0.9),
        'Automatic gearbox up-shift point, 0.75..1.2 (clamped). For each gear the game finds the speed where the next '
        'gear pulls harder (after drag and rolling resistance, with this gear at least halfway from MinRPM to RedLine) '
        "and shifts up at value x that speed, down below 0.9 x the lower gear's up-shift speed. Without such a speed "
        'it shifts at 70 % (1st gear) or 75 % of RedLine, not scaled by the value. Default 0.9.',
    ),
    _not_read('attach', IniInt(), 'read in the brake and tyre sections only'),
    _not_read('basename'),
    _not_read('displayname', why=_DISPLAYNAME),
]

_CAR_REAREND_KEYS = [
    _not_read('attach', IniInt(), 'read in the brake and tyre sections only'),
    _not_read('basename'),
    _not_read('displayname', why=_DISPLAYNAME),
    _not_read('Mass', IniFloat(), "only [basic]'s Mass is read"),
    _k(
        'FinalGearRatio',
        IniFloat(),
        "Final drive ratio of the rear wheels. The gearbox's rpm per speed and automatic shift points use the larger "
        'of the two final ratios.' + _REQ,
    ),
    _k(
        'FrontFinalGearRatio',
        IniFloat(default=0.0),
        'Final drive ratio of the front wheels: a car driving its front wheels needs it (0 gives them no drive). '
        'Default 0. Shipped: 911t 3.44, murcie 2.53, diablovt 4.55 (rear 3.90), modenas 0.0.',
    ),
    _not_read('LockingDifferential', IniInt()),
]

_TIRE_TYPES = (
    '0 Bias Ply, 1 Bias Belted, 2 Radial, 3 Performance, 4 Stock Car, 5 Bias Ply Rain, 6 Bias Belted Rain, 7 Radial '
    'Rain, 8 Performance Rain, 9 Eagle GTS, 10 High Performance, 11 T7000 Radial, 12 MVD HP Radial Type II'
)


def _tire_keys(which: str):
    return [
        _k(
            'TypeCode',
            IniInt(),
            f"Tyre type, from the game's built-in tyre table: {_TIRE_TYPES}. Each type has a lateral force curve and "
            'an aligning moment curve, 25 points every 2 degrees of slip angle (see SlipAngleScale); there are no '
            'longitudinal curves. Some types share curves (7 and 11 are the same tyre). A value outside 0..12 reads '
            'whatever follows the table. Shipped: 10.' + _REQ,
        ),
        _k(
            'attach',
            IniInt(),
            'Which tyres the section sets: 10 = front, any other value = rear; the section name does not matter. '
            'With the same value in both sections the other axle keeps empty tyre values. Shipped: 10 in [tire_front], '
            '11 in [tire_rear].' + _REQ,
        ),
        _not_read('basename'),
        _not_read('displayname', why=_DISPLAYNAME),
        _not_read('mass', IniFloat(), "only [basic]'s Mass is read; each tyre section adds a fixed 12 kg"),
        _k(
            'SectionWidth',
            IniInt(unit='mm'),
            'Tyre width, mm. With AspectRatio and WheelDiameter it sets the radius. The tyre curve is multiplied by '
            'sqrt(width / 215) (limited to 0.9..1.5) but the road friction only by up to 5 %, so tyres wider than '
            'about 237 mm gain force that the friction limit then cuts. Each section wider than 215 mm adds a little '
            'drag (up to 0.005 to AeroDragCoefficient).' + _REQ,
        ),
        _k('AspectRatio', IniInt(unit='%'), 'Sidewall height, % of the width (see SectionWidth).' + _REQ),
        _k(
            'WheelDiameter',
            IniInt(unit='in'),
            'Rim diameter, inches (see SectionWidth). The rolling radius shrinks 5 mm per 1000 N of load (at most 5 '
            'cm) and grows up to 1 cm as the wheel spins; the automatic gearbox uses the unloaded rear radius.' + _REQ,
        ),
        _not_read('SpeedIndex', IniInt()),
        _not_read('CamberAngle', IniFloat()),
        _k(
            'RollingResistanceFactor',
            IniFloat(default=1.0),
            'Rolling resistance: from 2 m/s each wheel on the ground is slowed by (speed^2 x 2.74e-6 + 0.011) x value '
            'x its load, x 1.5 on gravel, 2 on grass and leaves, 2.5 on dirt and snow, 3 on cobbles, and up to x 8 at '
            'large slip angles. A negative value pushes the car. Default 1.0.',
        ),
        _k(
            'PeakFriction',
            IniFloat(default=1.6),
            "The tyre's road friction. The game raises it to at least the curve's peak at a 4000 N load (TypeCode 10: "
            '1.425 x ForceScale, 1.639 at the usual 1.15; most shipped tyres sit at this floor). Times the road grip '
            '(paved 1.0, gravel 0.8, grass 0.7, ice 0.1; computer-driven cars most likely always paved) and the width '
            "factor (0.95..1.05) it limits the tyre: above it the friction circle cuts the tyre's forces. It also caps "
            'ABS braking and scales the wheelspin threshold. In game, an F50 rear raised from 1.0 to 5.0 gave more '
            'traction, harder slides and almost no wheelspin. Default 1.6.',
        ),
        _k(
            'ForceScale',
            IniFloat(default=1.0),
            "Scale of the tyre type's lateral force curve. The force also grows with the wheel load (about x 1 at 4000 "
            'N, slower than the load) and the width (see SectionWidth). On a tyre at the PeakFriction floor it raises '
            'the friction too: more grip in every direction and less wheelspin. The body leaning in a corner adds a '
            'little grip at every slip angle (3 degrees: about 1.6 % of the load). Default 1.0.',
        ),
        _k(
            'SlipAngleScale',
            IniFloat(default=1.0),
            'Stretches both curves along the slip angle: entry i at (i + 1) x 2 degrees / value, so higher peaks at a '
            'smaller angle. Default 1.0. Shipped: 31 [tire_front] sections lack it (22 of them have the unread '
            '`SlipAngle`, 2.0 in the traffic cars).',
        ),
        _not_read('SlipAngle', IniFloat(), 'SlipAngleScale is read instead'),
        _k(
            'AligningMomentScale',
            IniFloat(default=1.0),
            "Scale of the type's aligning moment curve, x a load factor (load / 4000 N up to 1, then 2.83 x that - 2, "
            "at most 5) x the width factor, plus 0.15 of ForceScale's lean term. The handling uses only the size of "
            "the four wheels' moments, as a damping against the car's rotation: the sign does not matter. The front "
            "pair's signed average most likely drives the force feedback (not traced). Default 1.0.",
        ),
        _k(
            'SlipRatio',
            IniFloat(default=1.0),
            'How much sideways grip a spinning or locked wheel keeps: its lateral force x the slip ratio curve ^ value '
            '(the curve is 1 up to 15 % slip, 0.65 at 100 %, 0.5 when locked). Only while the tyre is over its '
            "friction limit, below 65 km/h, and most likely only on the player's car. Default 1.0.",
        ),
        _k(
            'MaxRenderTravelUp',
            IniFloat(default=0.0762, unit='m'),
            'How far the drawn wheel moves up, m. Default 0.0762 (3 in). Shipped: 0 in most files (the drawn wheel '
            'never rises above its rest).',
        ),
        _k(
            'MaxRenderTravelDown',
            IniFloat(default=-0.1524, unit='m'),
            'How far the drawn wheel moves down, m (negative). Default -0.1524 (6 in).',
        ),
        _k(
            'TractionCoefft',
            IniFloat(default=0.4),
            "Wheelspin threshold: the wheel rolls with the road while the tyre's combined force (cornering, drive and "
            'braking) stays below value x static friction x load; above it, it can spin up or lock. Higher means less '
            'wheelspin and locking; in a corner the wheels spin sooner. Spin never cuts the drive force directly: it '
            'acts through the engine revs and SlipRatio. Default 0.4; shipped only in tsuv/car.ini (2.0).',
        ),
        _not_read('NominalPressure', IniFloat()),
    ]


def _brake_keys(which: str):
    return [
        _k(
            'attach',
            IniInt(),
            'Which brakes the section sets: 10 = front, any other value = rear; the section name does not matter. Each '
            'brake section adds 8 kg to the mass.' + _REQ,
        ),
        _not_read('basename'),
        _not_read('displayname', why=_DISPLAYNAME),
        _not_read('Mass', IniFloat(), "only [basic]'s Mass is read"),
        _not_read('Efficiency', IniFloat()),
        _not_read('Thickness', IniFloat()),
        _not_read('BrakeType', IniInt()),
        _k(
            'BrakeMaterialType',
            IniInt(),
            'Brake material, a factor of the brake torque: 0: 0.85, 1: 0.9, 2: 0.95, 3 and any other value: 1.0. '
            'Shipped: 2, 3.' + _REQ,
        ),
        _k(
            'BrakeDiameter',
            IniInt(unit='mm'),
            'Disc diameter, mm. Brake torque = the material factor x (diameter in m / 2)^2 x pi x 16.31013 x 2500 x '
            'the brake input (above 1 m/s wheel speed).' + _REQ,
        ),
        _k(
            'ABS',
            IniInt(),
            'Anti-lock brakes, 0 / 1 (any non-zero value acts). With ABS the foot brake is capped by the friction left '
            "after the cornering force, and the wheel can't lock. The handbrake and non-ABS brakes are not capped, and "
            'a non-ABS front brake loses force as the slip angle grows.' + _REQ,
        ),
    ]


_CAR_INI_SECTIONS = [
    _section('basic', 'basic', _CAR_BASIC_KEYS, 'Mass, body, aerodynamics, steering, drive layout and suspension'),
    _section(
        'display_data',
        'Display_Data',
        [
            _not_read('Time0To60'),
            _not_read('TimeQuarterMile'),
            _not_read('TimeMile'),
            _not_read('TopSpeed'),
            _not_read('MaxHP'),
        ],
        "The car's figures for the front end; not read by the game (the front end takes them from Cars.ini)",
    ),
    _section('engineblock', 'engineblock', _CAR_ENGINE_KEYS, 'Engine: rpm range, torque curve, inertia'),
    _section('transmission', 'transmission', _CAR_TRANSMISSION_KEYS, 'Gearbox: gears, ratios and shifting'),
    _section('rearend', 'rearend', _CAR_REAREND_KEYS, 'Final drive ratios'),
    _section('tire_rear', 'tire_rear', _tire_keys('rear'), 'Rear tyres (the axle is set by `attach`)'),
    _section('tire_front', 'tire_front', _tire_keys('front'), 'Front tyres (the axle is set by `attach`)'),
    _section('brake_rear', 'brake_rear', _brake_keys('rear'), 'Rear brakes (the axle is set by `attach`)'),
    _section('brake_front', 'brake_front', _brake_keys('front'), 'Front brakes (the axle is set by `attach`)'),
    _section(
        'horn',
        'horn',
        [
            _k(
                'dbAudio',
                IniString(max_length=32),
                'Horn sound code, up to 31 characters; empty or `NULL`: none. In no shipped file.',
            )
        ],
        'Horn sound (not in the shipped files)',
    ),
    _section('skins', 'Skins', [_not_read('NumberSkins', IniInt())], 'Not read by the game'),
    _section(
        'audio',
        'audio',
        [
            _k(
                'enginetype',
                IniInt(),
                "Engine sound type: the opponents' engine sounds in a race of 2 or more cars (`genopp` when their bank "
                "fails to load; missing: the previous car's value) and the local player's own engine sound (missing: "
                '0).',
            ),
            _k(
                'horntype',
                IniInt(default=99),
                "Horn sound type, for every car: below 16 one of the game's horn banks, otherwise (or when that bank "
                'fails to load) `genhorn.bnk`. Default 99.',
            ),
        ],
        'Engine and horn sounds, always read from car.ini, whichever file the physics come from',
    ),
    _section('render', 'render', [_not_read('vehicletype', IniInt())], 'Not read by the game'),
    _section('addon', 'addon', [_not_read('num', IniInt()), _not_read('addon01')], 'Not read by the game'),
]


class Nfs6CarIni(IniFile):
    """`Cars/<car>/car.ini`: the car's physics (the local players' cars, traffic)"""

    ini_role = (
        "`car.ini`: the local players' cars (a player's police car too), most likely network players' cars and "
        'traffic; its [audio] is read for every car'
    )

    @property
    def schema(self) -> dict:
        return {
            **super().schema,
            'block_description': f'NFS Hot Pursuit 2 PC car physics, {self.ini_role}. The game picks one of the four '
            "files by the car's role and reads them the same way, in section order; a missing required key leaves the "
            'later sections unread. Keys ignore case, there is no comment syntax, and of repeated sections the first '
            "counts. Most likely a network car's physics come from a network message instead (not traced).",
        }

    Fields = ini_fields_class(_CAR_INI_SECTIONS)


class Nfs6CarHpIni(Nfs6CarIni):
    ini_role = (
        '`car_hp.ini`: a local player\'s car labelled "NFS" on the starting grid (most likely the NFS Edition cars), '
        'or every car with the launch option `-hp`'
    )
    Fields = ini_fields_class(_CAR_INI_SECTIONS)


class Nfs6CarCopIni(Nfs6CarIni):
    ini_role = (
        '`car_cop.ini`: most likely the computer-driven police cars, or every car with the launch option `-cop` '
        '(unless car_hp.ini applies)'
    )
    Fields = ini_fields_class(_CAR_INI_SECTIONS)


class Nfs6CarRacerIni(Nfs6CarIni):
    ini_role = '`carracer.ini`: most likely the computer-driven racers'
    Fields = ini_fields_class(_CAR_INI_SECTIONS)


# ---------------------------------------------------------------------------------------------------------------------
# vehicle.ini
# ---------------------------------------------------------------------------------------------------------------------


def _skin_keys(with_color: bool = True, numbered: bool = False):
    """[skinNN] (`numbered`: some keys have a default), [skinhp], [skincop]"""

    def preset(value):
        return (value, f' Default {value}.') if numbered else (None, '')

    green, green_text = preset(200)
    blue, blue_text = preset(220)
    paint, paint_text = preset(6.0)
    glass, glass_text = preset(60.0)
    rubber, rubber_text = preset(60.0)
    keys = []
    if with_color:
        keys.append(
            _k(
                'color_id',
                IniString(max_length=32),
                'Colour name of the skin: black, blue, red, yellow, white, silver, gold, purple, green, brown, orange, '
                'light blue or light green (exact case); any other name means no colour. The game picks skins by it '
                '(a random one among several of a colour), and one front end list shows only skins with a colour. '
                'Most likely also the colour the police radio names (not traced).',
            )
        )
    keys += [
        _k(
            'specular_red',
            IniInt(),
            'Red of the paint highlight colour, 0..255. A skin is read only when it has this key: the [skinNN] '
            'sections end at the first one without it. The highlight colour is this colour + the lighting.ini sun '
            'colour x specular_sun_intensity / 255, at most 255 per channel.',
        ),
        _k(
            'specular_green',
            IniInt(default=green),
            'Green of the paint highlight colour, 0..255 (see specular_red).' + green_text,
        ),
        _k('specular_blue', IniInt(default=blue), 'Blue of the paint highlight colour, 0..255.' + blue_text),
        _k(
            'specular_paint_exponent',
            IniFloat(default=paint),
            'Specular exponent (sharpness) of the paint highlight, also used by the generic car material.' + paint_text,
        ),
        _k(
            'specular_glass_exponent',
            IniFloat(default=glass),
            "Specular exponent of the glass's white highlight." + glass_text,
        ),
        _k(
            'specular_rubber_exponent',
            IniFloat(default=rubber),
            "Specular exponent of the rubber's white highlight." + rubber_text,
        ),
        _k(
            'specular_sun_intensity',
            IniInt(default=0),
            'How much of the sun colour is added to the paint highlight, 0..255 (see specular_red). Default 0.',
        ),
        _k(
            'addons_enable',
            IniInt(default=0),
            "1: this skin shows the car's add-on geometries (named `ADDON_...`); 0 (default) hides them. Only add-ons "
            'among the first geomdata.ini `geomnum` geometries are shown.',
        ),
        _not_read('addons_enabled', IniInt(), 'a misspelling of addons_enable'),
        _not_read('m_price', IniInt(), 'the game reads `paintcost`'),
    ]
    return keys


_PAINT_KEYS = [
    _k(
        'paintname',
        IniString(max_length=79),
        'Text id of the paint name (kTxt...). The game reads [paintcolorN] only for a skin it reads (same N). '
        'Missing: text id 0x325, swatch 255 / 160 / 0 / 160 (painta / r / g / b), cost 100.',
    ),
    _k(
        'painta',
        IniInt(default=0),
        "Alpha of the paint's colour swatch in the menus, 0..255. In a race the swatch colour is also the racer's "
        'colour, most likely its HUD marker (not traced).',
    ),
    _k('paintr', IniInt(default=0), 'Swatch red, 0..255.'),
    _k('paintg', IniInt(default=0), 'Swatch green, 0..255.'),
    _k('paintb', IniInt(default=0), 'Swatch blue, 0..255.'),
    _k(
        'paintcost',
        IniInt(),
        'Price of the paint, most likely (no reader found). Non-zero replaces the price of 100, 0 keeps it. Missing: '
        'the last paintcost read before, of any car (an undefined value before the first one). In no shipped file.',
    ),
    _not_read('m_price', IniInt(), 'the game reads `paintcost`'),
]

_GLOW_KEYS = [
    _k(
        'glow_sizex',
        IniFloat(unit='m'),
        'Width of the glow sprite, m; no default. The sprite is centred only when glow_sizex equals glow_sizey, as '
        'in every shipped glow.',
    ),
    _k('glow_sizey', IniFloat(unit='m'), 'Height of the glow sprite, m; see glow_sizex.'),
    _k('glow_red', IniInt(default=0), 'Colour, red 0..255.'),
    _k('glow_green', IniInt(default=0), 'Colour, green 0..255.'),
    _k('glow_blue', IniInt(default=0), 'Colour, blue 0..255.'),
    _k('glow_alpha', IniInt(default=0), 'Opacity, 0..255.'),
    _k(
        'glow_flashfreq',
        IniFloat(default=0.0, unit='s'),
        'Flash time, s: the glow is shown and hidden in turn for this long each, starting when its light group is '
        'switched on. 0 (default) or less: steady. Police lights use 0.1..0.13.',
    ),
    _k(
        'glow_fadeonangle',
        IniInt(default=0),
        'No effect: the light group decides how its glows are drawn (brake, head and reversing lights fade with the '
        'viewing angle on a quad fixed to the car, police lights face the camera). In no shipped file.',
    ),
    _k('glow_shape', IniString(max_length=31), "Name of the glow sprite's image in Cars/common.fsh (0001..0003)."),
]


def _light_group(field, section, text):
    return _section(
        field,
        section,
        [
            _k(
                'glow_num',
                IniInt(),
                'Number of glows in the group: attach_bone1.. and attach_glow1.. are read up to it. At most 7 (an 8th '
                "glow's bone overwrites attach_glow1); attach_glow is not checked against [lightglows] glow_num.",
            ),
            _k(
                'attach_bone',
                IniArray(IniString(max_length=255), 8, 'attach_bone%d', first_index=1),
                "Skeleton bone each glow sits on: one of the game's 45 car bone names, exact case (LIGHT_TAIL_LEFT1, "
                "LIGHT_REVERSE1, LIGHT_COP_B...). A bone the car's skeleton lacks puts the glow at the car's origin; "
                'an unknown name, or a missing key, gives an undefined position.',
            ),
            _k(
                'attach_glow',
                IniArray(IniInt(), 8, 'attach_glow%d', first_index=1),
                'Index of the [lightglowN] each glow draws. Default 0.',
            ),
        ],
        text,
    )


_VEHICLE_INI_SECTIONS = [
    _section(
        'effects',
        'effects',
        [
            _k(
                'specular_hotspot_exponent',
                IniFloat(default=40.0),
                "Specular exponent of the paint's second highlight, the hot spot, whose colour follows the paint "
                'highlight colour and the light level (partly not traced). Default 40 (the traffic cars); every racer '
                'and cop file has 55.',
            ),
            _k(
                'fresnel_scaler',
                IniFloat(default=3.0),
                'No effect found: the value reaches the car shaders, but none of them reads it. Default 3.',
            ),
            _k(
                'wheelAnimSpeed',
                IniFloat(default=2.5),
                "Fastest drawn wheel spin, turns per second: the drawn wheels turn with the wheels' speed (most likely "
                "their spin: not traced), capped at this. 0: the drawn wheels don't turn. Default 2.5; clkgtr has 0.5.",
            ),
        ],
        'Shading constants and wheel animation',
    ),
    _section(
        'splatshadow',
        'splatshadow',
        [
            _k(
                'scale',
                IniFloat(default=0.75),
                "Size of the car's shadow: its half width and half length are those of the bounds.ini boundsnormal "
                'box x this. Default 0.75.',
            )
        ],
        'Shadow',
    ),
    _section(
        'verticalfudge',
        'verticalfudge',
        [
            _k(
                'height',
                IniFloat(default=0.0),
                'No effect: the game reads it, but the code using it never runs. Default 0. In no shipped file.',
            )
        ],
        'Not in the shipped files',
    ),
    _section(
        'damage',
        'damage',
        [
            _k(
                'bouncetrunk',
                IniFloat(default=0.0),
                'Swing limit of bone DAMAGE08 (most likely the trunk lid) once damage zone 7 is over 90 % of its '
                "maximum: it swings between 0 and this with the car's accelerations. Most likely degrees (not traced). "
                '0 (default): no swing; needs the visual damage (see disabled).',
            ),
            _k(
                'bouncehood',
                IniFloat(default=0.0),
                'Swing limit of bone DAMAGE02 (most likely the hood) once damage zone 0 is over 70 % of its maximum: '
                "it swings between 0 and this with the car's accelerations. Most likely degrees (not traced). 0 "
                '(default): no swing; needs the visual damage (see disabled).',
            ),
            _k(
                'disabled',
                IniInt(default=0),
                'Non-zero: no visual damage. The visual damage also needs graphics detail 3 or 4 (the front end counts '
                "as 3) and the car's animbank.o. Default 0.",
            ),
        ],
        'Visual damage (only the first [damage] section counts: cl55amg has two)',
    ),
    _section(
        'wheel_front',
        'wheel_front',
        [
            _k(
                'renderoffset',
                IniFloat(default=0.0, unit='m'),
                'Height offset of the drawn front wheels and front brakes, m, added to their drawn suspension travel '
                '(not traced in detail; none in the front end). Default 0.',
            )
        ],
        'Front wheel drawing',
    ),
    _section(
        'wheel_rear',
        'wheel_rear',
        [
            _k(
                'renderoffset',
                IniFloat(default=0.0, unit='m'),
                'Height offset of the drawn rear wheels and rear brakes, m, added to their drawn suspension travel '
                '(not traced in detail; none in the front end). Default 0.',
            )
        ],
        'Rear wheel drawing',
    ),
    _section(
        'driver',
        'driver',
        [
            _k(
                'leftsidedrive',
                IniInt(default=0),
                "Non-zero: the driver plays another animation when the car's reverse state changes (the one switching "
                'the reversing lights), as on a mirrored track (most likely the track direction option: not traced). '
                "It does not move the driver: the seat is the skeleton's PLAYER bone. Shipped: hsvcgts, ts50.",
            )
        ],
        'Driver model',
    ),
    _section(
        'vehicletype',
        'vehicletype',
        [_not_read('type', why="TailsLab's car export reads it for lighting.json")],
        'Not read by the game',
    ),
    (
        'skins',
        IniSectionGroup(
            IniGroupSection(
                _skin_keys(numbered=True), 'Section name, `skin00`..`skin19` (the game reads only these, in order)'
            ),
            r'skin\d+',
            lambda i: f'skin{i:02d}',
            'Paint skins [skin00]..[skin19]: the skins of `skin.viv`',
        ),
        {
            'description': 'Paint skins `[skin00]`..`[skin19]`, read in order up to the first without specular_red. '
            'A non-traffic car without skins gets one default skin (except crnvic, index 7 of Cars.ini). [skin15] '
            'and [skin16] are read but never used: those skin ids are [skincop] and [skinhp].'
        },
    ),
    (
        'paint_colors',
        IniSectionGroup(
            IniGroupSection(_PAINT_KEYS, 'Section name, `paintcolor<N>` of skin N'),
            r'paintcolor\d+',
            lambda i: f'paintcolor{i}',
            'Front end paint swatches [paintcolor0]..',
        ),
        {'description': 'Front end paint swatches `[paintcolorN]`, one per skin read (same N).'},
    ),
    _section(
        'skinhp',
        'skinhp',
        _skin_keys(),
        'Skin 16, `skinhp.fsh` of `skin.viv`, read when it has specular_red; it also lists the hp version of the car '
        '(most likely the NFS Edition: not traced) in the front end',
    ),
    _section(
        'skincop',
        'skincop',
        [k for k in _skin_keys(with_color=False)],
        'Skin 15, `skincop.fsh`, drawn with the cop driver, read when it has specular_red; it also lists the car in '
        "the front end's cop list",
    ),
    _section(
        'lightglows',
        'lightglows',
        [_k('glow_num', IniInt(), 'Number of [lightglowN] sections read.')],
        'Light glow sprites',
    ),
    (
        'light_glows',
        IniSectionGroup(
            IniGroupSection(_GLOW_KEYS, 'Section name, `lightglow<N>`'),
            r'lightglow\d+',
            lambda i: f'lightglow{i}',
            'Glow sprites [lightglow0]..',
        ),
        {'description': 'Glow sprites `[lightglow0]`.., up to [lightglows] glow_num.'},
    ),
    _light_group('brakelights', 'brakelights', 'Brake light glows, facing back'),
    _light_group('coplights', 'coplights', 'Police light glows'),
    _light_group('headlights', 'headlights', 'Headlight glows, facing forward'),
    _light_group('reverselights', 'reverselights', 'Reversing light glows, facing back'),
]


class Nfs6VehicleIni(IniFile):
    block_description = (
        "NFS Hot Pursuit 2 PC `Cars/<car>/vehicle.ini`: the car's looks: shading, paint skins and swatches, visual "
        'damage, wheel drawing and light glows'
    )

    Fields = ini_fields_class(_VEHICLE_INI_SECTIONS)


# ---------------------------------------------------------------------------------------------------------------------
# Cars.ini
# ---------------------------------------------------------------------------------------------------------------------

_CARS_KEYS = [
    _k(
        'name',
        IniString(max_length=12),
        'Folder name of the car (`Cars/<name>/`), at most 11 characters: a longer one breaks the paths of all its '
        'files. The game also finds a car by it, ignoring case.',
    ),
    _k(
        'mfrname',
        IniString(max_length=79),
        "Text id of the maker's name (kTxt...), shown in the front end's car info. Missing: `name` is taken as the "
        'text id (no text unless it is one).',
    ),
    _k(
        'displayname',
        IniString(max_length=79),
        "Text id of the car's name, shown in the car info. Missing: mfrname's text id.",
    ),
    _k(
        'class',
        IniInt(default=-1),
        'Car class, 1 (the exotics) to 5 (the Elise class); traffic cars have 4. Default -1.',
    ),
    _k(
        'traffic',
        IniString(max_length=24),
        'Traffic car when the value contains `true` (case-sensitive). Random traffic picks among these cars; they '
        'have no driver model.',
    ),
    _k(
        'price',
        IniInt(default=0),
        'Price of the car. 0 (default) on a racing car (not traffic): owned from the start.',
    ),
    _k(
        'nfsprice',
        IniInt(default=0),
        "Price of the car's hp and cop versions: the shop charges the higher of price and nfsprice for them, from the "
        'same balance as price. Values below 2000, and a missing key, give 2000. Most likely NFS points, from the '
        "key's name (not traced).",
    ),
    _k(
        'stat0to60ID',
        IniString(max_length=79),
        "Text id of the 0-60 figure, the first line of the front end's car info; id 0 (kTxtNULL) hides the line. "
        "Missing: displayname's text id.",
    ),
    _k(
        'statTSID',
        IniString(max_length=79),
        'Text id of the top speed in the car info, shown while a game option (most likely the speed unit: not '
        "traced) is 0, statTSKPHID otherwise; id 0 hides the line. Missing: the previous key's text id.",
    ),
    _k(
        'statTSKPHID',
        IniString(max_length=79),
        'Text id of the top speed in km/h, shown while that option is non-zero; id 0 hides the line. Missing: the '
        "previous key's text id.",
    ),
    _k(
        'statHPID',
        IniString(max_length=79),
        "Text id of the power, the car info's last line; id 0 hides it. Missing: the previous key's text id.",
    ),
]


class Nfs6CarsIni(IniFile):
    block_description = (
        "NFS Hot Pursuit 2 PC `Cars/Cars.ini`: the car list, read with each car's bounds.ini and vehicle.ini. Its "
        'comment says it must match GameRules.h'
    )

    Fields = ini_fields_class(
        [
            (
                'cars',
                IniSectionGroup(
                    IniGroupSection(_CARS_KEYS, 'Section name, `car<N>` (the list index)'),
                    r'car\d+',
                    lambda i: f'car{i}',
                    'The cars [car0]..',
                ),
                {
                    'description': 'The cars `[car0]`.., read in order up to the first without `name`; at most 64 '
                    '(a 65th overwrites other game data). The game counts the first 24 again as their hp and cop '
                    "versions. Index 7 (crnvic) gets no default skin and the front end's car list shows it only "
                    'among the cops'
                },
            )
        ]
    )


# ---------------------------------------------------------------------------------------------------------------------
# bounds.ini, geomdata.ini, damage.ini, lod.ini
# ---------------------------------------------------------------------------------------------------------------------


def _bounds_keys():
    names = ['min_x', 'min_y', 'min_z', 'max_x', 'max_y', 'max_z']
    return [
        _k(
            n,
            IniFloat(unit='m'),
            f'Box {n.replace("_", " ")}, m, in car space (X across, Y up, Z along the car); no default.',
        )
        for n in names
    ]


class Nfs6BoundsIni(IniFile):
    block_description = (
        "NFS Hot Pursuit 2 PC `Cars/<car>/bounds.ini`: the car's bounding boxes, read only when the file exists"
    )

    Fields = ini_fields_class(
        [
            _section(
                'boundsnormal',
                'boundsnormal',
                _bounds_keys(),
                "The car's box: max_x, max_y and max_z are the physics body's half sizes (at least 0.25 m each, min is "
                'not used for it), and the whole box places the damage zones and sizes the shadow',
            ),
            _section(
                'boundsaddon',
                'boundsaddon',
                _bounds_keys(),
                'Most likely the box with the add-ons (9 cars have a higher max_y and lower min_z here); no use of it '
                'found',
            ),
        ]
    )


class Nfs6GeomDataIni(IniFile):
    block_description = (
        'NFS Hot Pursuit 2 PC `Cars/<car>/geomdata.ini`: the levels of detail of each geometry of the car model '
        '(`car.viv` `car.o`), one section per geometry, named as in the model. The name (case-sensitive) also sets '
        'its blending (ALPHA_TRANS, ALPHA_ADD), add-ons (ADDON_) and the steering wheel (GEOM_STEERINGWHEEL: drawn '
        'only in the front end, most likely)'
    )

    Fields = ini_fields_class(
        [
            _section(
                'geomdata',
                'geomdata',
                [
                    _k(
                        'geomnum',
                        IniInt(),
                        'Number of geometry sections (the game reads one per geometry of the model anyway). Add-on '
                        '(`ADDON_`) geometries past this number stay hidden. The game has room for 77 geometries and '
                        'does not check it. Default 0.',
                    )
                ],
                'Header',
            ),
            (
                'geometries',
                IniSectionGroup(
                    IniGroupSection(
                        [
                            _k(
                                'damageversion',
                                IniInt(default=0),
                                "Most likely marks a geometry that has a damaged version (from the key's name); no use "
                                'found. Shipped: 1 on 191 of 1039 geometries.',
                            ),
                            _k(
                                'lodon',
                                IniFloat(default=100.0),
                                'Highest level of detail at which the geometry is drawn: drawn while lodoff < level <= '
                                "lodon. The car's level is 100 x (1 - camera distance / 100 m), 1 to 100 (65 at 35 m, "
                                '10 at 90 m); 50 m instead of 100 at graphics detail 0, at most 65 at details 0 and 1, '
                                '100 in the front end. Default 100; shipped 100, 75, 65, 50.',
                            ),
                            _k(
                                'lodoff',
                                IniFloat(default=0.0),
                                'Level of detail at or below which the geometry is hidden (see lodon); 65 or more '
                                'hides it for good at graphics details 0 and 1. Default 0: never hidden. Shipped 0, '
                                '10, 50, 65, 75.',
                            ),
                            _k(
                                'damagezoneid',
                                IniInt(default=-1),
                                "Damage zone of the geometry: one of the car's 10 (0..9; the trunk geometry has 7) or "
                                '-1 (default). No use of it found.',
                            ),
                            _not_read('type', why='no reader in geomdata.ini'),
                        ],
                        'Geometry name as in the model',
                    ),
                    r'(?!geomdata$).+',
                    lambda i: f'geometry{i}',
                    'Geometries',
                ),
                {'description': 'One section per geometry of the model: its levels of detail and damage zone'},
            ),
        ]
    )


class Nfs6DamageIni(IniFile):
    block_description = (
        'NFS Hot Pursuit 2 PC `Cars/<car>/damage.ini`. Not read by the game: its 10 damage zones are built in'
    )

    Fields = ini_fields_class(
        [_section('damage', 'damage', [_not_read('zonenum', IniInt(), 'the file is never opened')], 'Not read')]
    )


class Nfs6LodIni(IniFile):
    block_description = (
        'NFS Hot Pursuit 2 PC `Cars/<car>/lod.ini` (15 cars have one, all empty). Not read by the game: the levels of '
        "detail of a car are geomdata.ini's lodon / lodoff"
    )

    Fields = ini_fields_class([])


# ---------------------------------------------------------------------------------------------------------------------
# Cameras.ini, RearView.ini, reflection.ini
# ---------------------------------------------------------------------------------------------------------------------


def _chase_keys(arm: float, height: float, pitch: float, fov: float, rotation: float, acc: bool = True):
    keys = [
        _k(
            'ArmLength',
            IniFloat(default=arm, unit='m'),
            'Distance from the car to the camera, m: the camera sits sqrt(ArmLength^2 - ArmHeight^2) behind the car '
            f'and ArmHeight above it, lagging by the yaw and pitch springs. Keep it at least ArmHeight. Default {arm}.',
        ),
        _k('ArmHeight', IniFloat(default=height, unit='m'), f'Camera height above the car, m. Default {height}.'),
        _k(
            'YawBackTension',
            IniFloat(default=0.2),
            "Damping of the camera's sideways lag behind the car: higher swings back slower, with less overshoot. "
            'It doubles while the lag grows. Default 0.2.',
        ),
        _k(
            'YawOutTension',
            IniFloat(default=0.5),
            'Spring pulling the camera back behind the car: higher keeps it closer behind. Stronger past a lag of 1/16 '
            'turn (22.5 degrees); 0: the sideways lag is not computed. Default 0.5.',
        ),
        _k(
            'PitchBackTension',
            IniFloat(default=0.25),
            "Damping of the camera's pitch lag, as YawBackTension. Default 0.25.",
        ),
        _k(
            'PitchOutTension',
            IniFloat(default=1.5),
            "Spring pulling the camera's pitch lag back, as YawOutTension: stronger past a lag of 1/24 turn (15 "
            'degrees) and above 60 mph (26.8 m/s), growing with the speed. 0: the pitch lag is not computed. Default '
            '1.5.',
        ),
        _k(
            'Pitch',
            IniFloat(default=pitch),
            'View tilt in turns (1 = 360 degrees), positive down: 0.026 is 9.4 degrees down, the shipped 0.9667 is 12 '
            f'degrees up. Default {pitch}.',
        ),
    ]
    if acc:
        keys += [
            _k(
                'AccSpring',
                IniFloat(default=3.0),
                'Stiffness of the camera distance spring while the camera is pushed back (e.g. accelerating). With '
                "AccelerationEnhancement the car's acceleration moves the camera up to 3 m farther or 1 m closer "
                '(braking counts 3 times as much); below 5 mph it settles back. Default 3.',
            ),
            _k('AccDamper', IniFloat(default=2.0), 'Its damping. Default 2.'),
            _k(
                'DeAccSpring',
                IniFloat(default=20.0),
                'Stiffness of the distance spring while the camera is pulled in (e.g. braking), as AccSpring. Default '
                '20.',
            ),
            _k('DeAccDamper', IniFloat(default=12.0), 'Its damping. Default 12.'),
        ]
    keys += [
        _k('FOV', IniFloat(default=fov, unit='deg'), f'Field of view, degrees. Default {fov}.'),
        _k(
            'RotationTension',
            IniFloat(default=rotation),
            f'No effect found: it damps the camera roll, which the game keeps at 0. Default {rotation}.',
        ),
    ]
    return keys


def _bumper_keys():
    return [
        _k(
            'FOV',
            IniFloat(default=90.0, unit='deg'),
            'Field of view, degrees; SpeedEnhancement does not change it. Default 90.',
        ),
        _k('ArmHeight', IniFloat(default=0.38, unit='m'), 'Camera height, m. Default 0.38.'),
        _k(
            'Pitch',
            IniFloat(default=0.418),
            'No effect found: the bumper view looks straight along the car. Default 0.418.',
        ),
    ]


_CAMERA_VIEWS = [
    ('high', 6.3, 1.5, 0.026, 71.5, 4.0, True),
    ('low', 5.1, 1.5, 0.026, 71.5, 4.0, True),
    ('bird', 17.0, 3.75, 1.009, 55.0, 4.0, False),
]


# each reader keeps its values three times (0x40a2a0...); a camera picks the set by the game rules kNumPlayers and
# kOptionsSplitScreenType (0x40f1e0...)
_CAMERA_SETS = (
    ('', 'one player'),
    ('-2plr', 'split screen, most likely side by side'),
    ('-2ptb', 'split screen, most likely top and bottom'),
)


def _camera_sections():
    sections = [
        _section(
            'master',
            'master',
            [
                _k(
                    'JumpCamera',
                    IniInt(default=2),
                    'Jump camera: 0 never, 1 shot 1 at every jump, other values shots 1, 2 and 3 in turn. Shown only '
                    'while the jump camera option is on. Default 2.',
                ),
                _k(
                    'AccelerationEnhancement',
                    IniInt(default=1),
                    "Non-zero: the chase cameras' distance follows the car's acceleration (see AccSpring). Default 1.",
                ),
                _k(
                    'SpeedEnhancement',
                    IniInt(default=1),
                    'Non-zero: the field of view of the low, high and bird views widens with the speed, towards FOV + '
                    '1.4 x (speed in m/s - 22.35) above 50 mph (22.35 m/s), at most 170 degrees. Default 1; shipped '
                    '0.',
                ),
                _k(
                    'LookBackTarget',
                    IniInt(default=1),
                    'No effect found: the game stores it, but nothing reads it. Default 1.',
                ),
            ],
            'Camera options',
        )
    ]
    for view, arm, height, pitch, fov, rotation, acc in _CAMERA_VIEWS:
        for suffix, who in _CAMERA_SETS:
            name = view + suffix
            sections.append(
                _section(
                    name.replace('-', '_'),
                    name,
                    _chase_keys(arm, height, pitch, fov, rotation, acc),
                    f'{view.capitalize()} chase view, {who}',
                )
            )
    for suffix, who in _CAMERA_SETS:
        name = 'bumper' + suffix
        sections.append(_section(name.replace('-', '_'), name, _bumper_keys(), f'Bumper view, {who}'))
    sections.append(
        _section(
            'jump',
            'jump',
            [
                _k(
                    'JumpThreshold',
                    IniFloat(default=16.0),
                    'Jump shot trigger: a shot starts once the car has been in the air for more than this many physics '
                    'steps, with the jump camera option on, a chase or bumper view active, a speed of at least 50 mph '
                    'and a condition on the car body (not traced). Default 16.',
                ),
                _k('JumpMinimumHold', IniFloat(default=0.75, unit='s'), 'Shortest time a shot shows, s. Default 0.75.'),
                _k('JumpMaximumHold', IniFloat(default=2.75, unit='s'), 'Longest time a shot shows, s. Default 2.75.'),
            ]
            + [
                item
                for i in (1, 2, 3)
                for item in (
                    _k(
                        f'JumpClockSpeed{i}',
                        IniFloat(default=0.5),
                        f'Game clock rate during jump shot {i} (0.5: half speed; below 0 counts as 0), restored when '
                        "the shot ends. The shot's hold timer runs 1 / value times as fast. Default 0.5.",
                    ),
                    _k(
                        f'JumpFOV{i}',
                        IniFloat(default=45.0, unit='deg'),
                        f'Field of view of shot {i}, degrees; beyond 1 m from the car the view uses FOV x (1 - 0.5 / '
                        'distance). Default 45.',
                    ),
                    _k(
                        f'JumpAmountLeadCar{i}',
                        IniFloat(default=5.0),
                        'No effect found: the jump camera looks at the car itself. Default 5.',
                    ),
                    _k(
                        f'JumpCameraHeight{i}',
                        IniFloat(default=3.0),
                        f'Lowest camera height of shot {i} above the car, m: the camera stands at a chosen point (not '
                        'traced), raised to max(point height + 2 m, car height + this). Default 3.',
                    ),
                )
            ],
            'Jump camera',
        )
    )
    sections.append(
        _section(
            'matrix',
            'matrix',
            [
                _k(
                    'MatrixSpeed',
                    IniFloat(default=0.1),
                    'Orbit speed of the 360 camera, turns per update. The orbit starts at -0.25 turn and returns to '
                    'the previous view after one turn. Default 0.1.',
                ),
                _k('MatrixFOV', IniFloat(default=60.0, unit='deg'), 'Its field of view, degrees. Default 60.'),
                _k(
                    'MatrixArmVectorX',
                    IniFloat(default=4.5, unit='m'),
                    'Orbit radius across the car (x), m, plus an offset (not traced). Default 4.5.',
                ),
                _k(
                    'MatrixArmVectorY',
                    IniFloat(default=0.0, unit='m'),
                    'Camera height above the car, m; the camera also rises from -0.71 m to +0.71 m during the orbit. '
                    'Default 0.',
                ),
                _k(
                    'MatrixArmVectorZ',
                    IniFloat(default=7.88, unit='m'),
                    'Orbit radius along the car (z), m, plus the same offset; the orbit starts behind the car. '
                    'Default 7.88.',
                ),
            ],
            'Matrix (360) camera: one orbit around the car, used with the 360 camera option',
        )
    )
    return sections


class Nfs6CamerasIni(IniFile):
    block_description = (
        'NFS Hot Pursuit 2 PC `Cars/Cameras.ini`: the race cameras, the same for every car, read when the file '
        'exists; `-2plr` / `-2ptb` sections are the split screen views'
    )

    Fields = ini_fields_class(_camera_sections())


_NO_REARVIEW = 'the file is never opened'


class Nfs6RearViewIni(IniFile):
    block_description = (
        'NFS Hot Pursuit 2 PC `Cars/RearView.ini`. Not read by the game: it never opens this file. Where the rear '
        'view mirror takes its settings from is not traced'
    )

    Fields = ini_fields_class(
        [
            _section(
                'mirror',
                'mirror',
                [_not_read(n, IniFloat(), _NO_REARVIEW) for n in ('ScreenX', 'ScreenY', 'width', 'height')],
                'Not read',
            ),
            _section(
                'texture',
                'texture',
                [_not_read(n, IniInt(), _NO_REARVIEW) for n in ('width', 'height', 'bpp')]
                + [_not_read(n, IniFloat(), _NO_REARVIEW) for n in ('topCrop', 'botCrop')],
                'Not read',
            ),
            _section(
                'rendering',
                'rendering',
                [
                    _not_read(n, IniInt(), _NO_REARVIEW)
                    for n in (
                        'on',
                        'fov',
                        'AspectRatio',
                        'rate',
                        'sky',
                        'persist',
                        'gobs',
                        'particles',
                        'cars',
                        'effects',
                    )
                ],
                'Not read',
            ),
        ]
    )


class Nfs6ReflectionIni(IniFile):
    block_description = (
        "NFS Hot Pursuit 2 PC `Cars/reflection.ini`: the brightness of the environment map, most likely the cars' "
        'reflections (not traced), read when the graphics card supports it. Without the file each channel is 255'
    )

    Fields = ini_fields_class(
        [
            _section(
                'brightness',
                'brightness',
                [
                    _k(
                        c,
                        IniInt(default=255),
                        f'Environment map brightness, {c} 0..255 (only the low byte counts). Default 255.',
                    )
                    for c in ('red', 'green', 'blue')
                ],
                'Reflection brightness',
            ),
            _section(
                'render',
                'render',
                [
                    _not_read('cubeface_dimension', IniInt(), 'both maps are always 128 x 128'),
                    _not_read('enviromap_dimension', IniInt(), 'both maps are always 128 x 128'),
                ],
                'Not read',
            ),
        ]
    )


# ---------------------------------------------------------------------------------------------------------------------
# cartable.viv: engine sound tables (CRDl)
# ---------------------------------------------------------------------------------------------------------------------

CRDL_TABLES_OFFSET = 0x168
CRDL_TABLE_SIZE = 0x200


class Nfs6EngineAudioTable(DeclarativeCompoundBlock):
    """`audio/sfx/cartable.viv` items `engine.rpm`, `engine.ctb`, `engine.htb`, `engine.ltb`, `engine.btb` ("CRDl")"""

    block_description = (
        'NFS Hot Pursuit 2 PC engine sound table ("CRDl"), an item of `audio/sfx/cartable.viv` (the identical '
        '`Cars/cartable.viv` is not read). The game plays the 8 slots of `engine.ctb` and the 8 of `engine.ltb` '
        '(most likely coast and load), crossfaded by the throttle (most likely); `engine.htb` and `engine.btb` are '
        "never loaded. Each slot's volume follows the engine rpm through its volume table, between the car.ini "
        "MinRPM and RedLine; the pitch comes from the rpm and the car's audio settings, the pitch tables are never "
        'read. `engine.rpm` must be there for the sound to follow the rpm, but its data is never read'
    )
    serializer = 'CompleteJsonSerializer'

    class Fields(DeclarativeCompoundBlock.Fields):
        magic = (UTF8Block(length=4, value_validator=Eq('CRDl')), {'description': 'Magic "CRDl"'})
        version = (IntegerBlock(length=1), {'description': 'Version: 2 in every file'})
        relocated = (
            IntegerBlock(length=1),
            {'description': 'Set to 1 by the game once it has turned the offsets into pointers; 0 in the files'},
        )
        unk0 = (IntegerBlock(length=1), {'description': '0 in every file', 'is_unknown': True})
        unk1 = (IntegerBlock(length=1), {'description': '0 (engine.rpm) or 100', 'is_unknown': True})
        header_values = (
            ArrayBlock(child=IntegerBlock(length=2), length=12),
            {
                'description': 'Twelve 16-bit values, the same in every file (20, 15, 500, 0, 200, 0, 100, 40, 300, 0, '
                '100, 0); no use found',
                'is_unknown': True,
            },
        )
        slots = (
            ArrayBlock(child=IntegerBlock(length=1, is_signed=True), length=8),
            {
                'description': "Engine sample of each slot, an index into the car's engine sounds (0 lelo, 1 lemd, "
                '2 lehi, 3 lxlo, 4 lxmd, 5 lxhi, 6 ceid, 7 cemd, 8 cehi, 9 cxid, 10 cxmd, 11 cxhi: the `<name>.bnk` '
                "banks of the car's engine viv); -1: unused. The game plays 16 voices when engine.ltb's slot 1 is "
                "used, else 8 when engine.ctb's slot 0 is, else none"
            },
        )
        reserved = (
            ArrayBlock(child=IntegerBlock(length=1), length=0x100),
            {'description': 'Zeros in every file', 'is_unknown': True},
        )
        volume_table_offsets = (
            ArrayBlock(child=IntegerBlock(length=4), length=8),
            {
                'description': "Per slot: offset of its volume table, counted from this entry's own position; 0 for an "
                'unused slot'
            },
        )
        pitch_table_offsets = (
            ArrayBlock(child=IntegerBlock(length=4), length=8),
            {
                'description': "Per slot: offset of its pitch table, counted from this entry's own position; 0 for an "
                'unused slot. Never read by the game: it takes the pitch from the rpm'
            },
        )
        tables = (
            ArrayBlock(
                child=ArrayBlock(child=IntegerBlock(length=1, is_signed=True), length=CRDL_TABLE_SIZE),
                byte_length=(REMAINING, 'file size - 0x168'),
            ),
            {
                'description': 'The tables, 512 signed bytes each. The game reads a volume table from entry 32 (at the '
                'car.ini MinRPM) to entry 436 (at RedLine), every third or fourth entry; 127 is full volume. The '
                'pitch tables are never read'
            },
        )
        trailing = (
            ArrayBlock(child=IntegerBlock(length=1), byte_length=(REMAINING, 'rest')),
            {'description': 'Bytes after the last whole table (none in the files)'},
        )

    @staticmethod
    def table_index(offsets_field: str, slot: int, offset: int):
        """Index in `tables` of a slot's table: entry address + offset, from the start of the tables"""
        if not offset:
            return None
        base = 0x128 if offsets_field == 'volume_table_offsets' else 0x148
        pos = base + 4 * slot + offset - CRDL_TABLES_OFFSET
        return pos // CRDL_TABLE_SIZE if pos >= 0 and pos % CRDL_TABLE_SIZE == 0 else None


# file name (lower case) -> block class
NFS6_CAR_INI_FILES = {
    'car.ini': Nfs6CarIni,
    'car_hp.ini': Nfs6CarHpIni,
    'car_cop.ini': Nfs6CarCopIni,
    'carracer.ini': Nfs6CarRacerIni,
    'vehicle.ini': Nfs6VehicleIni,
    'bounds.ini': Nfs6BoundsIni,
    'geomdata.ini': Nfs6GeomDataIni,
    'damage.ini': Nfs6DamageIni,
    'lod.ini': Nfs6LodIni,
    'cars.ini': Nfs6CarsIni,
    'cameras.ini': Nfs6CamerasIni,
    'rearview.ini': Nfs6RearViewIni,
    'reflection.ini': Nfs6ReflectionIni,
}


def nfs6_car_ini_class(file_path: str):
    """The block of an NFS HP2 PC car spec INI file: by its name, in a `Cars` folder (`Cars/<car>/` or `Cars/`)"""
    parts = file_path.replace('\\', '/').split('/')
    name = parts[-1].lower()
    block = NFS6_CAR_INI_FILES.get(name)
    if block is None:
        return None
    folders = [p.lower() for p in parts[:-1]]
    if name in ('cars.ini', 'cameras.ini', 'rearview.ini', 'reflection.ini'):
        return block if folders and folders[-1] == 'cars' else None
    return block if len(folders) >= 2 and folders[-2] == 'cars' else None


def _camel(name: str) -> str:
    return ''.join(p[:1].upper() + p[1:] for p in name.replace('-', '_').split('_') if p)


# every section and section group block, under a class name of its own (`Nfs6CarIniBasic`...): the docs list each
# one's keys, the GUI's block_class_mro starts with it
NFS6_CAR_SPEC_SECTIONS = []


def _name_sections(file_class):
    for name, field_block in file_class().field_blocks:
        block = field_block.child if isinstance(field_block, IniSectionGroup) else field_block
        if isinstance(block, IniSection) and block.__class__ in (IniSection, IniGroupSection):
            block.__class__ = type(f'{file_class.__name__}{_camel(name)}', (block.__class__,), {})
            NFS6_CAR_SPEC_SECTIONS.append(block)


for _file_class in (
    Nfs6CarIni,
    Nfs6VehicleIni,
    Nfs6CarsIni,
    Nfs6BoundsIni,
    Nfs6GeomDataIni,
    Nfs6DamageIni,
    Nfs6CamerasIni,
    Nfs6RearViewIni,
    Nfs6ReflectionIni,
):
    _name_sections(_file_class)
