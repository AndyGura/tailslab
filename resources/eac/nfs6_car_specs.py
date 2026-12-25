"""
NFS Hot Pursuit 2 PC car spec files (`Cars/<car>/*.ini`, `Cars/*.ini`, `audio/sfx/cartable.viv`), typed INI files
(`resources/eac/ini.py`) with every key the shipped files have and every key NFSHP2.exe reads.

Key descriptions come from NFSHP2.exe (nfs-web `decomp/nfs6/NFSHP2.exe.gzf`, names there): the reader and what it does
with a missing key, where the value goes and the code that uses it. A key "not read" has no string in the executable
(checked with a scan of every string of the exe), or its string is read only in other sections (said so).
Readers: `Ini_GetString` 0x527460 (copies at most n - 1 characters), `Ini_GetInt` 0x527560 (`sscanf("%d")`),
`Ini_GetFloat` 0x527650 (`sscanf("%f")`); a missing key leaves the variable as it was, so the value set before the
read is the default. "Required": a missing key logs `ERROR: [section] key missing from <car>` (0x538140) and makes
the car's load fail: the section's reader reads no later required key (their fields take the value read before;
[basic] still reads its optional keys, [transmission] stops at a missing NumberOfGears / GearShiftDelay), CarIni_Load
reads no later section (0x422d0f: after a failed [basic] no brake / tyre mass and no tyre-width drag), and the car
loads on with "HCVehicle <car> has a fatal physic problem!" (0x415030). "error logged": a missing optional key logs
the same error, the load goes on.
"""

from typing import Dict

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
_DISPLAYNAME = (
    'the exe reads `displayname` in Cars.ini (0x42f240) and, as `displayName` (lookups ignore case), Tracks.ini '
    '(0x43eb00) only'
)


def _k(name, block, text):
    return (name, block, {'description': text})


def _not_read(name, block=None, why='no such string in the executable'):
    return _k(name, block or IniString(), f'Not read by NFSHP2.exe ({why}).')


def _section(field, section, keys, text):
    return (field, IniSection(section, keys, text), {'description': text})


# ---------------------------------------------------------------------------------------------------------------------
# car.ini, car_hp.ini, car_cop.ini, carracer.ini
# ---------------------------------------------------------------------------------------------------------------------

_BASIC = 'CarIni_ReadBasic 0x420020'
_VEH = 'the car physics object (HCVehicle)'

_CAR_BASIC_KEYS = [
    _k(
        'Mass',
        IniFloat(unit='kg'),
        f'Car mass, kg. {_BASIC} -> HCVehicle +0x208; +0x20c (unsprung mass) = Mass x 0.1. Each brake section adds 8 '
        'kg and each tyre section 12 kg to both (0x422bd0, 0x4222c0), so the simulated mass is Mass + 40 kg: the rigid '
        "body's mass (HCVehicle_SetupBody 0x414550 -> RigidBody_Setup 0x4439c0: body +0x20, 1 / mass at +0x24; 0 "
        'becomes 1000 kg). The accelerations are (the four tyre forces + air drag) / (Mass + 40) and -downforce / '
        '(Mass + 40) (HCVehicle_TyreForces 0x426600; in the air 0x4241f0); the inertia is of Mass + 40 '
        '(HCVehicle_SetupInertia 0x415570). Each step with 2 or more wheels on the ground the wheel loads start at '
        '(Mass + 40) x FrontGripBias / 2 per front wheel and (Mass + 40) x (1 - FrontGripBias) / 2 per rear wheel, x '
        '(9.81 + a cornering term) (0x425c30); the longitudinal load transfer is -acceleration x HeightOfGravity x '
        '0.909 / WheelBase x (Mass + 40) / 2 (0x426e60); also the automatic gearbox (0x415780, 0x419d70) and 0x419830 '
        '/ 0x419a40. The roll and pitch terms take the sprung mass (+0x208 - +0x20c, 0x415a30, 0x4271a0, 0x42a850), '
        'Mass x 0.9: the 40 kg are unsprung.' + _REQ,
    ),
    _not_read('PercentUnsprungMass', IniFloat()),
    _k(
        'BodyShape',
        IniInt(),
        f'Body shape. {_BASIC} -> +0x228. HCVehicle_SetupInertia 0x415570 picks the pitch and roll factors of the '
        'inertia tensor (1, 3, 7: pitch 0.60, roll 0.70; 4, 5: 0.65, 0.85; 6: 0.65, 0.80; any other: 0.83, 0.84) from '
        'the body box (full width W, height H, length L = 2 x the half-extents body +0x78 / +0x7c / +0x80: bounds.ini '
        'boundsnormal max_x / max_y / max_z): pitch = (H^2 + L^2) x mass x factor / 4, roll = (W^2 + H^2) x mass x '
        "factor / 3. 0x414450 sets the box faces' air drag factors body +0x1d4 / +0x1d8 / +0x1dc (side, top, front: 0, "
        '7: 0.9, 1, 0.95; 1: 0.8, 1, 0.95; 6: 0.9, 1, 0.8; any other: 0.8, 1, 0.8) of the airborne drag (0x443fc0) and '
        "passes it to 0x41bdc0, which scales points of the body's collision box (0 and 3 leave it a box). Shipped: 0, "
        '1, 3, 4, 6.' + _REQ,
    ),
    _k(
        'WheelBase',
        IniFloat(unit='m'),
        f'Distance between the axles, m. {_BASIC} -> +0x210: axles at +/- WheelBase / 2 (HCVehicle_SetupGeometry '
        '0x415a30), the steering lock atan(WheelBase / TurningCircleRadius), the pitch limits atan(Travel / '
        "WheelBase), the aerodynamic pitch moment (0x424660), the inner front wheel's Ackermann angle (0x427460), the "
        'wheel loads (0x425c30) and their transfer (0x426e60, 0x4271a0).' + _REQ,
    ),
    _k(
        'FrontTrackWidth',
        IniFloat(unit='m'),
        f'Front track, m. {_BASIC} -> +0x214: front wheels at x = -/+ FrontTrackWidth / 2 (0x414a50); frontal area = '
        "VehicleHeight x FrontTrackWidth x 0.8 (0x415a30); also the inner front wheel's Ackermann angle (0x427460: "
        'atan2(WheelBase, WheelBase / tan|angle| - FrontTrackWidth)), the front lateral load transfer (0x426e60) and '
        "the wheels' rolling speeds (0x426470)." + _REQ,
    ),
    _k(
        'RearTrackWidth',
        IniFloat(unit='m'),
        f'Rear track, m. {_BASIC} -> +0x218: rear wheels at x = +/- RearTrackWidth / 2 (0x414a50); RearTrackWidth / 2 '
        'is the lateral offset in the slip angles of all four wheels (0x427680; FrontTrackWidth is not used there); '
        "also the rear lateral load transfer (0x426e60) and the wheels' rolling speeds (0x426470)." + _REQ,
    ),
    _k(
        'VehicleHeight',
        IniFloat(unit='m'),
        f'Body height, m. {_BASIC} -> +0x21c: frontal area for the air drag = VehicleHeight x FrontTrackWidth x 0.8 '
        '(0x415a30).' + _REQ,
    ),
    _k(
        'HeightOfGravity',
        IniFloat(unit='m'),
        f"Height of the centre of gravity, m. {_BASIC} -> +0x220: the rigid body's centre of gravity offset body +0x30 "
        '= value - body +0x7c (0x415a30; value x 0.909 - body +0x7c from 0x414450 at every HCVehicle_SetupBody); value '
        "x 0.909 is the forces' height in the drag's pitch moment (0x424660), the longitudinal and lateral load "
        'transfer (0x426e60), the tyre torques (0x4280d0) and the wheel loads (0x425c30). Body roll stiffness = '
        'FrontRollStiffness + RearRollStiffness - value x 0.318 x 9.81 x sprung mass x pi / 180 (+0x158, 0x415a30 -> '
        '0x42a850); body pitch stiffness = 2 x one roll stiffness - value x 0.455 x 9.81 x sprung mass x pi / 180 '
        '(0x42a850); +0x15c = (Mass + 40) x value x 0.591 x 9.81 / (roll stiffness sum - sprung mass x value x 0.591 x '
        '9.81 x pi / 180) (0x415a30, read by 0x419a40).' + _REQ,
    ),
    _k(
        'RearSlideFactor',
        IniFloat(default=0.85),
        f'Sideways slide damping (driving aid). {_BASIC} -> +0x234 = max(value, 0); missing: 0.85 (error logged). '
        'HCVehicle_Update 0x424f70: while it is above 0, 3 or 4 wheels touch (+0x1c0 > 2), 0x414160 is true (no '
        '+0x1f34 controller, or its vtable +0x2c call returns 0 and its kind (0x4afdb0) is not 2: which cars, not '
        "traced), the controller's vtable +0xc8 call returns 0, the rigid body's +0x260 is 0, the forward velocity "
        '+0xc60 is above 6 m/s and the steering output +0x1f38 and the sideways velocity have opposite signs, each '
        "step takes value / 30 of the body's sideways velocity (car axes, centre of mass) away. Shipped: 0 in car.ini "
        '/ car_hp.ini, 1.85..6.48 in carracer.ini, 0..7.34 in car_cop.ini.',
    ),
    _k(
        'FrontGripBias',
        IniFloat(),
        f"Front axle's share of the static weight, 0..1. {_BASIC} -> +0x224: the centre of gravity is (1 - value) x "
        'WheelBase behind the front axle (+0x70) and value x WheelBase ahead of the rear one (+0x74, 0x415a30; rigid '
        "body +0x34). Each step a front wheel's load starts at (Mass + 40) x value / 2 and a rear one's at (Mass + 40) "
        "x (1 - value) / 2, x (9.81 + a cornering term) (0x425c30); +0x70 / +0x74 divide the drag moment's load "
        "transfer (0x424660) and are lever arms of the lean's weight shift (0x4271a0), the tyre torques (0x4280d0) and "
        'the slip angles (0x427680). Also 0x419830 / 0x419a40 (+0xfc, +0x100).' + _REQ,
    ),
    _k(
        'AISpeedFactor',
        IniFloat(default=1.0),
        f'AI driver speed factor, 0..1. {_BASIC} -> +0x240, clamped to 0..1; missing: 1.0 (error logged, not '
        "required). 0x4a6c70 (vtable +0xd4 of the AI driver classes) returns min(value x the ground's static grip / "
        "paved road's (surface table 0x43e400, when below 1), 1); 0x4c4bb0 (an AI driver's target speed) multiplies a "
        'requested speed at or under SpeedGovernor by 1 - (1 - requested / SpeedGovernor) x (1 - that): 1 leaves it; '
        'not applied with SpeedGovernor 0. Shipped: 0..0.97 in carracer.ini.',
    ),
    _k(
        'AeroDragCoefficient',
        IniFloat(),
        f'Air drag coefficient (Cd). {_BASIC} -> +0x1f4: drag force = 0.601 x Cd x frontal area x speed^2 '
        "(HCVehicle_AeroDrag 0x424660, 0.601 = air density / 2), also in the automatic gearbox's shift speeds "
        '(0x415780) and top speed (0x419d70). Each tyre section wider than 215 mm adds min((width - 215) x 0.00004, '
        "0.005) (0x4222c0). In the air the rigid body's drag takes it too (body +0x1d0, 0x414450 -> 0x443fc0, with "
        "BodyShape's face factors)." + _REQ,
    ),
    _k(
        'AeroFrontDownforceCoefficient',
        IniFloat(unit='kg per m/s'),
        f'Front downforce, kg-force per m/s of speed on the front axle. {_BASIC} -> +0x1f8: each front wheel gets '
        'value x |speed| x 9.81 x 0.5 N (HCVehicle_Downforce 0x424530): linear in speed. The total of both axles also '
        'pushes the body down in the air (0x4241f0; its conditions not traced).' + _REQ,
    ),
    _k(
        'AeroRearDownforceCoefficient',
        IniFloat(unit='kg per m/s'),
        f'Rear downforce, kg-force per m/s on the rear axle. {_BASIC} -> +0x1fc: each rear wheel gets value x |speed| '
        "x 9.81 x 0.5 N (0x424530); in the air as the front's." + _REQ,
    ),
    _k(
        'BodyLiftCoefficient',
        IniFloat(),
        f"Lift coefficient. {_BASIC} -> +0x200: while all four wheels touch the ground and the rigid body's word "
        '+0x254 is 0, each wheel load changes by -0.601 x value x frontal area x speed^2 / 4, speed the forward '
        'velocity +0xc60, each load clamped to 0 (0x424660): positive values take load off the wheels (less grip), '
        'negative ones add it; no force on the body itself. Shipped: -3..0.' + _REQ,
    ),
    _k(
        'UnderBodyDragCoefficient',
        IniFloat(default=1.1),
        f'Air drag of the floor while falling. {_BASIC} -> +0x204; missing: 1.1 (error logged). '
        'HCVehicle_UnderbodyDrag 0x424430 (from 0x424660): while the wheels have no ground contact (rigid body word '
        '+0x254 not 0) and the vertical velocity +0xc5c is 0 or downwards, an acceleration 0.601 x value x vertical '
        "velocity^2 x the body box's floor area (4 x body +0x78 x body +0x80) / mass, upwards in the car's axes, is "
        'added to the body velocity each 1/30 s step.',
    ),
    _k(
        'SpeedGovernor',
        IniFloat(default=0.0, unit='m/s'),
        f'Top speed limit, m/s, 0 = none. {_BASIC} -> +0x23c; missing: 0 (error logged). The exe tests value != 0 '
        "(0x429357, 0x4294fa): at or above it (forward velocity +0xc60) Engine_Update 0x429210 drops the engine's "
        "positive torque (engine braking stays) and caps its rpm at the gear's rpm of that speed; 0x4294a0 gives the "
        'wheels no drive torque (a negative value: no drive from standstill). A car placed with a speed '
        '(0x4164d0) gets at most this. The AI drivers (0x4c4bb0) cap their target speed at it and scale it by '
        'clamp((value - 55.88) / (92.54 - 55.88), 0, 1) (with a race setting); AISpeedFactor acts only when it is not '
        "0. Shipped: 0 in car.ini but elise 55.88 and m5 69.30, the racers' top speeds in carracer.ini "
        '(55.88..107.29).',
    ),
    _k(
        'TurningCircleRadius',
        IniFloat(unit='m'),
        f'Turning radius, m. {_BASIC} -> +0x24c: full steering lock = atan2(WheelBase, radius) (+0x7c, 0x415a30): the '
        "outer front wheel's angle is the steering output x the lock, the inner one's atan2(WheelBase, WheelBase / "
        'tan(that angle) - FrontTrackWidth), at full lock atan2(WheelBase, radius - FrontTrackWidth) (0x427460; both '
        'the output x the lock below 0.001 turns); the lock also divides the counter-steer bound of the steering '
        'limit (0x4289a0).' + _REQ,
    ),
    _k(
        'TurninRamp',
        IniFloat(),
        f'Steering speed. {_BASIC} -> +0x250 = value / 128. HCVehicle_Steering 0x4286f0: per physics step the wheel '
        'position +0x644 moves towards the input +0x640 by at most this (min(it, |input - position|)), clamped to '
        "-1..1; this rate while the position is at the centre or on the input's side, TurnoutRamp otherwise." + _REQ,
    ),
    _k(
        'TurnoutRamp',
        IniFloat(),
        f'Steering speed back to the centre. {_BASIC} -> +0x254 = value / 128 (HCVehicle_Steering 0x4286f0): the step '
        'limit while the position is off the centre on the side away from the input or the input is at the centre '
        '(released): input >= 0 and position < 0, or input <= 0 and position > 0. From the centre on, '
        'TurninRamp.' + _REQ,
    ),
    _k(
        'BaseDampingVelocity',
        IniFloat(default=8.9406, unit='m/s'),
        f'Speed where the steering limit starts, m/s. {_BASIC} -> +0x258; missing: 8.9406 (20 mph, error logged). '
        'HCVehicle_SteeringLimit 0x4289a0, each physics step after HCVehicle_Steering: f = clamp((|forward velocity '
        '+0xc60| - base) / range, 0, 1); the steering output +0x1f38 = sign(p) x min(f x p^2 + (1 - f) x |p|, 1), p '
        'the wheel position +0x644 (TurninRamp), clamped to min(-M, c)..max(M, c), M = DampingLimit x f + 1 - f, c = '
        "clamp(a rear wheel's slip angle / the steering lock, -1, 1) (wheel 3's while +0xc80, most likely the yaw "
        "rate, is above 0, else wheel 2's): at speed a part of the position gives less lock, a full one M of full "
        "lock, more towards c in a slide. The front wheels' angle is the output x the lock (0x427460).",
    ),
    _k(
        'RangeDampingVelocity',
        IniFloat(default=22.3515, unit='m/s'),
        f'Speed range over which the steering limit comes in, m/s. {_BASIC} -> +0x25c; missing: 22.3515 (50 mph, error '
        'logged) (0x4289a0).',
    ),
    _k(
        'DampingLimit',
        IniFloat(default=1.0),
        f'Steering range left above BaseDampingVelocity + RangeDampingVelocity, fraction of full lock. {_BASIC} -> '
        '+0x260; missing: 1.0 (error logged) (0x4289a0).',
    ),
    _not_read('DampeningLimit', IniFloat(), 'a misspelling of DampingLimit'),
    _not_read(
        'AllWheelSteering',
        IniInt(),
        "no such string; CarIni_ReadBasic sets the rear wheels' steer flag +0x248 to 0 (0x420b16, 0x414a50), so the "
        'rear wheel steering of 0x427460 never acts',
    ),
    _not_read('PowerSteering', IniInt()),
    _k(
        'FrontDriveRatio',
        IniFloat(),
        f"Front axle's share of the drive torque. {_BASIC} -> +0x230. HCVehicle_SetupWheels 0x414a50 keeps it only for "
        'four driven wheels; front wheels only: 1, otherwise 0. Each front wheel gets value / 2, each rear one (1 - '
        "value) / 2 (HCVehicle_SetupDrivetrain 0x415d30): a wheel's drive torque = its share x the drive torque x its "
        "axle's final ratio (FrontFinalGearRatio front, FinalGearRatio rear, 0x4294a0). Not 0: a rear wheel's "
        'longitudinal force beyond its friction x load goes to the diagonal front wheel (2 -> 1, 3 -> 0) up to that '
        "wheel's spare friction (0x4295e0)." + _REQ,
    ),
    _k(
        'driveWheels',
        IniArray(IniInt(), 4, 'driveWheels_%d'),
        'Driven wheels, 0 / 1 (kept as a byte): 0 front at x = -FrontTrackWidth / 2, 1 front at +, 2 rear at '
        '+RearTrackWidth / 2, 3 rear at - (HCVehicle_SetupWheels 0x414a50; most likely 0 front left, 1 front right, 2 '
        f'rear right, 3 rear left: handedness not traced). {_BASIC} -> bytes +0x238..; all 0: 2 and 3. 0x414a50 copies '
        'them to each wheel (+0xdd: 0x424d60, 0x424db0, the wheel spin 0x427dc0, 0x429bc0) and keeps FrontDriveRatio '
        'by them; the drive torque split itself goes by FrontDriveRatio (0x415d30, 0x4294a0). Each key required.',
    ),
    _k(
        'YawInertiaFactor',
        IniFloat(default=1.0),
        f'Scale of the yaw inertia. {_BASIC} -> +0x264, clamped to 0.3..2; missing: 1.0 (error logged). '
        "HCVehicle_SetupInertia 0x415570: yaw inertia = (L^2 + W^2) x mass x 0.2 x value, L / W the body box's full "
        'length / width (2 x body +0x80 / +0x78).',
    ),
    _k(
        'FrontRollStiffness',
        IniFloat(unit='N m/deg'),
        f'Front roll stiffness, N m per degree. {_BASIC} -> +0x268. Body roll (0x42a850) against front + rear - '
        'HeightOfGravity x 0.318 x 9.81 x sprung mass x pi / 180 (+0x158, 0x415a30); body pitch (0x42a850) against 2 x '
        'this value while the pitch angle +0x16c is negative (2 x RearRollStiffness otherwise) - HeightOfGravity x '
        "0.455 x 9.81 x sprung mass x pi / 180. The weight shift of the body's lean (0x4271a0) gives the front wheels "
        'rear / (front + rear) of sin(roll) x sprung mass x 9.81 and the rear wheels front / (front + rear) (the pitch '
        'shift alike): a stiffer front shifts more weight at the rear axle. Also 0x419a40 (+0x100) and +0x15c '
        '(0x415a30).' + _REQ,
    ),
    _k(
        'RearRollStiffness',
        IniFloat(unit='N m/deg'),
        f'Rear roll stiffness. {_BASIC} -> +0x26c, see FrontRollStiffness: the body pitch uses 2 x this value while '
        "+0x16c >= 0; the front wheels' share of the lean's weight shift is rear / (front + rear) (0x4271a0)." + _REQ,
    ),
    _k(
        'AntiDive',
        IniFloat(),
        f'{_BASIC} reads it into +0x270 and then FrontAntiRoll overwrites it: its value is never used, but a missing '
        'key fails the load.' + _REQ,
    ),
    _k(
        'AntiSquat',
        IniFloat(),
        f'{_BASIC} reads it into +0x274 and then RearAntiRoll overwrites it: never used, but required.' + _REQ,
    ),
    _k(
        'FrontAntiRoll',
        IniFloat(default=0.0),
        f'{_BASIC} -> +0x270 (over AntiDive); missing: 0 (error logged). HCVehicle_PitchFactor 0x42a310 takes 1 - '
        'value (clamped 0..1) as the pitch factor while +0xc54 (the forward acceleration, HCVehicle_TyreForces '
        "0x426600) is negative: it acts as anti-dive. The factor scales the tyre forces' pitch torque "
        "(HCVehicle_TyreTorques 0x4280d0), which reaches the body's spin only while the global 0x7221ed is set "
        '(0x426600).',
    ),
    _k(
        'RearAntiRoll',
        IniFloat(default=0.0),
        f'{_BASIC} -> +0x274 (over AntiSquat); missing: 0 (error logged). 0x42a310: 1 - value while +0xc54 (the '
        'forward acceleration) is positive (anti-squat), as FrontAntiRoll.',
    ),
    _k(
        'Damper',
        IniFloat(),
        f'Suspension damping (most likely a damping ratio). {_BASIC} -> +0x280 and +0x284 (front and rear, both the '
        "value). 0x42a850 (the body's pitch and roll on the ground): damping 2 x sqrt(stiffness x 57.3 x inertia x "
        'sprung mass / mass) x value x angular rate x 2 pi against the pitch / roll stiffness; roll with the mean of '
        '+0x280 / +0x284, pitch with +0x280 while the pitch rate is positive, else +0x284.' + _REQ,
    ),
    _k(
        'TravelFront',
        IniFloat(unit='m'),
        f'Front suspension travel, m. {_BASIC} -> +0x288: travel of wheels 0 and 1 (0x414a50); the body pitch is '
        'clamped to -atan(TravelRear / WheelBase)..atan(TravelFront / WheelBase) (0x415a30, 0x42a310, 0x42a850) and '
        "its roll to atan(the larger travel / the body box's width) (+0x110); the larger travel is also the wheels' "
        'reach for ground contact (0x42a6e0).' + _REQ,
    ),
    _k(
        'TravelRear',
        IniFloat(unit='m'),
        f'Rear suspension travel, m. {_BASIC} -> +0x28c: travel of wheels 2 and 3, as TravelFront.' + _REQ,
    ),
    _not_read('MaterialType', IniInt()),
    _not_read('attach', IniInt(), 'the exe reads `attach` in the brake and tyre sections only'),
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
    _not_read('MaxRenderTravelUp', IniFloat(), 'the exe reads it in the tyre sections only'),
    _not_read('MaxRenderTravelDown', IniFloat(), 'the exe reads it in the tyre sections only'),
]

_ENGINE = 'CarIni_ReadEngine 0x4218b0'
_CAR_ENGINE_KEYS = [
    _k(
        'FlyWheelInertiaFactor',
        IniFloat(default=1.0),
        f"Scale of the engine's inertia. {_ENGINE} -> +0x300; missing: 1.0 (error logged). Engine inertia = 0.18077 x "
        'value kg m^2 (HCVehicle_SetupDrivetrain 0x415d30): Engine_Update 0x429210 divides the engine torque by it and '
        "scales its clutch term by it ((engine speed - the driven wheels' speed through the gear) x inertia x clutch x "
        '30, 0x429248).',
    ),
    _not_read('mass', IniFloat(), 'the exe reads `Mass` in [basic] only'),
    _k(
        'MinRPM',
        IniInt(unit='rpm'),
        f'Lowest engine rpm. {_ENGINE} -> +0x290 (missing: 0, and RedLine and dbAudio_1 are then not read). The engine '
        'starts at it (0x42a240) and never turns slower: Engine_Update 0x429210 clamps the engine speed to '
        'MinRPM..min(RedLine, 12000) and sets it back to MinRPM, with the torque at MinRPM, while bit 0 of +0x634 is '
        'clear. Engine sound index = (rpm - MinRPM) x 127 / (RedLine - MinRPM), clamped 0..127 (0x435430). Gearbox '
        'model: no drive below it (0x419700), an up-shift crossing counts from (MinRPM + RedLine) / 2 rpm (0x415780). '
        'A car set to a speed takes the lowest forward gear turning faster than MinRPM (0x4164d0, 0x4166b0).' + _REQ,
    ),
    _k(
        'RedLine',
        IniInt(unit='rpm'),
        f"Maximum rpm. {_ENGINE} -> +0x294 (missing: MinRPM's value). The engine turns at most min(RedLine, 12000) "
        '(+0x1c, 0x42a2e0; Engine_Update 0x429210). No drive force above the speed at the red line in the current gear '
        '(0x4295e0); with the manual gearbox the driven wheels are held at that speed (0x427dc0) and a gear change '
        "that would turn the engine past it is refused (0x42a100). The torque curve is interpolated up to RedLine's "
        'entry (0x41fde0). Gearbox model: no drive above it (0x419700), fallback up-shift speeds at 70 % / 75 % of it '
        "(0x415780). Engine sound index 127 at RedLine (0x435430). The gears' rpm per m/s do not depend on it "
        '(0x419550; all 0 when RedLine is 0). RedLine equal to MinRPM (also a missing RedLine) makes the engine sound '
        'index divide by 0 (0x435430: IDIV by RedLine - MinRPM at 0x435452; called by 0x51d060, most likely the local '
        "players' engine sound; whether the fault is caught: not traced)." + _REQ,
    ),
    _k(
        'WarningLine',
        IniInt(unit='rpm'),
        f'{_ENGINE} -> +0x304 = min(value, RedLine); missing: RedLine x 7 / 8 (error logged). No reader of the value '
        'found.',
    ),
    _k(
        'torqueCurve',
        IniArray(IniFloat(unit='N m'), 25, 'torqueCurve_%d'),
        'Full throttle torque, N m, entry i at i x 500 rpm, linear in between (Engine_TorqueAtRpm 0x41fde0). '
        f'{_ENGINE} reads 25 entries (0..24) -> +0x29c; a missing one logs an error and is 0 (every shipped file stops '
        'at 23). Past the last non-zero entry the reader fills the curve falling: each entry the last one times r, r '
        'squared every step, r = the last decrease ratio of the curve (0.8 when it never decreased).',
    ),
    _k(
        'dbAudio',
        IniArray(IniString(max_length=4), 6, 'dbAudio_%d'),
        f'Engine sound codes. {_ENGINE} reads only dbAudio_1 (required; read only when MinRPM and RedLine were; 3 '
        'characters kept, `NULL` = none) into +0x298 (0x41fd90). No reader of +0x298 found: the engine sound is picked '
        'by [audio] enginetype. dbAudio_0, _2.._5 are not read. Shipped: dbAudio_1 = snx in every file.',
    ),
    _not_read('attach', IniInt(), 'the exe reads `attach` in the brake and tyre sections only'),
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

_TRANS = 'CarIni_ReadTransmission 0x421120'
_CAR_TRANSMISSION_KEYS = [
    _not_read('Mass', IniFloat(), 'the exe reads `Mass` in [basic] only'),
    _k(
        'NumberOfGears',
        IniInt(),
        f'Gears with reverse and neutral (8 = R, N, 6 forward), at most 8. {_TRANS} -> +0x30c: gear 0 reverse, 1 '
        'neutral (no drive, 0x4294a0), top gear NumberOfGears - 1 (0x429bc0, 0x42a100). More than 8 overruns the '
        "8-entry gear tables (0x419550 writes past its locals and +0xd4; gear 8's ratio is +0x334 = GearEfficiency_0, "
        'its efficiency the up-shift table +0x354). Missing: no later [transmission] key is read.' + _REQ,
    ),
    _k(
        'GearShiftDelay',
        IniInt(unit='steps'),
        f'Shift time in physics steps. {_TRANS} -> +0x310 = value, + 12 with the manual gearbox. A gear change sets '
        'the shift counter +0x64 to it (0x42a010, 0x42a090); while it counts down no drive torque reaches the wheels '
        '(0x4294a0), and with the manual gearbox the clutch is 1 - sin(90 degrees x steps left / value) (0x4290c0). '
        'Missing: no later [transmission] key is read.' + _REQ,
    ),
    _not_read(
        'Automatic',
        IniInt(),
        'no such string in the executable; the gearbox comes with the car: automatic for every AI, police and traffic '
        "car, the local players' setting (most likely the option of the player record +0x34, 0x4c9746) for theirs, "
        'passed through HCVehicle_Load 0x415030 to CarIni_Load 0x422bd0',
    ),
    _k(
        'GearRatios',
        IniArray(IniFloat(), 8, 'GearRatios_%d'),
        f'Gear ratios: 0 reverse, 1 neutral, 2.. forward. {_TRANS} -> +0x314; a missing one logs an error and is 0. '
        'Rpm per m/s = ratio x max(FinalGearRatio, FrontFinalGearRatio) x 60 / rear tyre circumference (0x419550; '
        'reverse always negative, neutral 0). Drive torque of a wheel = engine torque x clutch x efficiency x ratio x '
        "its axle's final ratio x its drive share (0x4294a0), / its radius (0x4295e0). The automatic gearbox's model "
        '(0x419700): drive force = torque x ratio x max final x efficiency / rear tyre radius.',
    ),
    _k(
        'GearEfficiency',
        IniArray(IniFloat(default=1.0), 8, 'GearEfficiency_%d'),
        f'Efficiency of each gear, 0..1. {_TRANS} -> +0x334 (x 0.97 with the automatic gearbox); missing: 1 (error '
        'logged); clamped to 0..1 by 0x415a30. Scales the drive force.',
    ),
    _k(
        'TorqueConverterRatio',
        IniFloat(default=0.0),
        f'{_TRANS} -> +0x384; missing: 0 (error logged). No reader: no load of +0x384 in the executable.',
    ),
    _k(
        'TorqueConverterMaxRPM',
        IniInt(default=0),
        f'{_TRANS} -> +0x388; missing: 0 (error logged). No reader: no load of +0x388 in the executable.',
    ),
    _k(
        'GearShiftPointCoefficient',
        IniFloat(default=0.9),
        f'Automatic up-shift point. {_TRANS} -> +0x38c, clamped to 0.75..1.2; missing: 0.9 (error logged). '
        'Gearbox_ShiftSpeed 0x415780 (up-shift speeds +0x354, 0x4154e0): up-shift speed = value x the speed (m/s, '
        "1..134) from which the next gear's net force (drive 0x419700 minus 9.81 x mass x rolling(v) x 1.1 and v^2 x "
        "drag x frontal area x 0.5905, at least 0) exceeds this gear's, the first such crossing where this gear turns "
        'at least (MinRPM + RedLine) / 2 rpm; without one, the speed at RedLine x 7 / 10 rpm (1st gear) or x 3 / 4 '
        '(not scaled by the value). The automatic gearbox (0x429bc0) shifts up above it and down below 0.9 x the lower '
        "gear's up-shift speed.",
    ),
    _not_read('attach', IniInt(), 'the exe reads `attach` in the brake and tyre sections only'),
    _not_read('basename'),
    _not_read('displayname', why=_DISPLAYNAME),
]

_CAR_REAREND_KEYS = [
    _not_read('attach', IniInt(), 'the exe reads `attach` in the brake and tyre sections only'),
    _not_read('basename'),
    _not_read('displayname', why=_DISPLAYNAME),
    _not_read('Mass', IniFloat(), 'the exe reads `Mass` in [basic] only'),
    _k(
        'FinalGearRatio',
        IniFloat(),
        "Final drive ratio of the rear wheels. CarIni_Load 0x422bd0 -> +0x374. The rear wheels' drive torque and speed "
        'go through it (0x4294a0, 0x4295e0, 0x4290c0); the gear tables and the gearbox model use max(FinalGearRatio, '
        'FrontFinalGearRatio) (0x419550, 0x419700, 0x415a30, 0x415d30).' + _REQ,
    ),
    _k(
        'FrontFinalGearRatio',
        IniFloat(default=0.0),
        "Final drive ratio of the front wheels. 0x422bd0 -> +0x378; missing: 0 (error logged). The front wheels' drive "
        'torque and speed go through it (0x4294a0, 0x4295e0, 0x4290c0): a car driving its front wheels needs it (0 '
        'gives them no drive). The gear tables and the gearbox model use the larger of the two final ratios (0x419550, '
        '0x419700, 0x415a30). Shipped: 911t 3.44, murcie 2.53, diablovt 4.55 (rear 3.90), modenas 0.0.',
    ),
    _not_read('LockingDifferential', IniInt()),
]

_TIRE = 'CarIni_ReadTire 0x4222c0 / 0x422550'
_TIRE_TYPES = (
    '0 Bias Ply, 1 Bias Belted, 2 Radial, 3 Performance, 4 Stock Car, 5 Bias Ply Rain, 6 Bias Belted Rain, 7 Radial '
    'Rain, 8 Performance Rain, 9 Eagle GTS, 10 High Performance, 11 T7000 Radial, 12 MVD HP Radial Type II'
)


def _tire_keys(which: str):
    return [
        _k(
            'TypeCode',
            IniInt(),
            'Tyre type, an index of the built-in tyre table 0x691890 of the executable (0xe8 bytes each: name, a base '
            'type 0 to 4, the lateral force and aligning moment curves of 25 floats; not bounds-checked: a value '
            f'outside 0..12 reads the data after the table): {_TIRE_TYPES}. {_TIRE} copies the base type to the tyre '
            "record +0x110 (HCVehicle_SetupWheels 0x414a50 copies it to the wheels' +0x120; no reader found) and the "
            'curves after a 0 (+0x38, +0xa0; 0x423ee0, 0x423f00). The lookups (0x423f30, 0x424080) read them at |the '
            'slip angle in turns x SlipAngleScale x 180|, capped at 25 (entry i at (i + 1) x 2 degrees), between two '
            'entries linearly. The table repeats curves: 7 and 11 are one record but for the name, 2 has their lateral '
            'force curve, 8 has the aligning moment curve (and base type) of 3; it has no longitudinal ones. Shipped: '
            '10.' + _REQ,
        ),
        _k(
            'attach',
            IniInt(),
            'Which tyre record the section fills: 10 = front (HCVehicle +0x390), any other value = rear (+0x4a4); the '
            f'section name does not decide it ({_TIRE}). [tire_front] is read first: with the same value in both '
            'sections [tire_rear] fills that record and the other one keeps its constructed values (0x423e20: zeros, '
            'scales 1). Shipped: 10 in [tire_front], 11 in [tire_rear].' + _REQ,
        ),
        _not_read('basename'),
        _not_read('displayname', why=_DISPLAYNAME),
        _not_read('mass', IniFloat(), 'the exe reads `Mass` in [basic] only; the tyre adds a fixed 12 kg'),
        _k(
            'SectionWidth',
            IniInt(unit='mm'),
            f'Tyre width, mm. {_TIRE} -> tyre record +0; radius = width x AspectRatio / 100000 + WheelDiameter x '
            '0.0127 m (0x414a50); each section wider than 215 adds min((width - 215) x 0.00004, 0.005) to '
            'AeroDragCoefficient (0x4222c0). HCVehicle_SetupWheels 0x414a50 gives the wheels of the axle the grip '
            'factor clamp(sqrt(width / 215), 0.9, 1.5) (+0x10c), which their lateral force and aligning moment are '
            'multiplied by (0x423f30, 0x424080): x 1 at 215, 0.9 up to 174, 1.5 from 484; their road friction takes it '
            "clamped to 0.95..1.05 (x PeakFriction, HCVehicle_Update 0x4252a0), so a wide tyre's force outgrows its "
            'friction and the friction circle (0x427c50) scales it down from a smaller slip angle (derived from the '
            "formulas, not observed). Most likely also the skid marks' width: width / 1000 m x (1 + 0.303 x |sin(slip "
            'angle)|) (0x4185e0 -> 0x4ced90, the skid mark code; not traced further).' + _REQ,
        ),
        _k('AspectRatio', IniInt(unit='%'), f'Sidewall height, % of the width. {_TIRE} -> record +4.' + _REQ),
        _k(
            'WheelDiameter',
            IniInt(unit='in'),
            f"Rim diameter, inches. {_TIRE} -> record +8. Each step of the tyre forces the rolling radius (the wheel's "
            '+0xd8) is the radius of 0x414a50 less 5 mm per 1000 N of load (at most 5 cm) and up to 1 cm more with the '
            "wheel's spin (0x426600); the gearbox model takes the unloaded rear radius (0x419550, 0x419700)." + _REQ,
        ),
        _not_read('SpeedIndex', IniInt()),
        _not_read('CamberAngle', IniFloat()),
        _k(
            'RollingResistanceFactor',
            IniFloat(default=1.0),
            f'{_TIRE} -> record +0x14; missing: 1.0 (error logged). 0x426c20: each wheel of the axle on the ground is '
            'slowed by (v^2 x 2.74e-6 + 0.011) x this x its load (from 2 m/s; x factors of the surface: 1.5 gravel, 2 '
            'grass and leaves, 2.5 dirt and snow, 3 cobbles, else 1; of the slip angle, 1 up to 8; of the slip ratio, '
            "0x427ab0), against the wheel's rotation: a negative value pushes the car. The automatic gearbox model "
            '(0x415780) does not read it.',
        ),
        _k(
            'PeakFriction',
            IniFloat(default=1.6),
            f"{_TIRE} -> record +0x18; missing: 1.6 (error logged); then raised to the largest of the type's lateral "
            "force curve x ForceScale x 0.00025 (the friction matching the curve's peak at a 4000 N load): with "
            'TypeCode 10 that is 1.425 x ForceScale (1.639 at the usual 1.15), above most shipped values (200 of the '
            '226 shipped tyre sections take the floor). HCVehicle_SetupWheels 0x414a50 copies it to the wheels of the '
            'axle (+0x110). The road friction, every physics step with two or more wheels on the ground '
            "(HCVehicle_Update 0x424f70, the loop at 0x4252a0): a wheel's static friction (+0x88) = the surface's "
            'static grip x clamp(its grip factor of SectionWidth, 0.95, 1.05) x this, its sliding friction (+0x8c) = '
            "the surface's sliding grip x the same (the surface table 0x6943a8, named by 0x43e000: entry 1 "
            'kPAVED_SURFACE 1.0 / 0.95, 2 GRAVEL 0.8 / 0.65, 3 GRASS 0.7 / 0.5, 6 WATER 0.5 / 0.3, 8 ICE and 9 SNOW '
            '0.1 / 0.08, 22 kSurface_Tar 0.1 / 0.06; every surface counts as entry 1 when 0x414160 is true). The '
            'static friction x the wheel load caps the brake torque (0x424950) at sqrt(it^2 - the lateral force^2) x '
            'the rolling radius while the wheel rolls slower than 0.25 m/s, and for the foot brake of a car with ABS '
            '(0x424db0); it starts the friction circle (0x427c50: above it the forces are scaled by sqrt(0.99 x the '
            'sliding friction x load / the force)) and scales the wheelspin threshold (TractionCoefft, 0x427dc0). The '
            "GUI's lateral grip chart draws the force through the friction circle. In game (the F50's rear "
            'at 1.0 / 3.0 / 5.0; 1.0 is below its floor 1.639): more traction, harder slides, about no wheelspin at '
            '5.0.',
        ),
        _k(
            'ForceScale',
            IniFloat(default=1.0),
            f"Scale of the type's lateral force curve. {_TIRE} -> record +0x24; missing: 1.0 (error logged). 0x423f30: "
            'lateral force = the curve x this x clamp((1.24533 - 0.242574 k) k + 0.00726, 0, 1.65), k = clamp(wheel '
            "load x 0.00025, 0, 2.5) (about x 1 at 4000 N), plus a camber term (the wheel's +0x18 x 1.8 x the load; "
            "+0x18 = |the body's angle +0x170 x 1.05| front, x 1.02 rear, at most 1/12, 0 for a wheel off the ground, "
            "HCVehicle_TyreForces 0x426600; +0x170 an angle of the body against the wheels' contact plane in turns, "
            "at most atan2(max(TravelFront, TravelRear), 2 x the rigid body's +0x78) either way, 0x415a30 / 0x42a850 "
            "/ 0x42a310, not traced further: a 3 degree lean adds 1.6 % of the load at the front), x the wheel's grip "
            'factor of SectionWidth (+0x10c); against the slip. Used '
            "from a speed of 0.25 m/s (0x4277d0); x 0.5 for a wheel whose bit of the car's mask +0x1f10 is set (most "
            "likely a punctured tyre, see TractionCoefft). Also raises PeakFriction's floor.",
        ),
        _k(
            'SlipAngleScale',
            IniFloat(default=1.0),
            f'{_TIRE} -> record +0x28; missing: 1.0 (error logged). Stretches both curves along the slip angle: entry '
            'i at (i + 1) x 2 degrees / this (0x423f30, 0x424080). Shipped: 31 [tire_front] sections lack it and take '
            '1.0 (22 of them have the unread `SlipAngle`, 2.0 in the traffic cars).',
        ),
        _not_read('SlipAngle', IniFloat(), 'the exe reads `SlipAngleScale`'),
        _k(
            'AligningMomentScale',
            IniFloat(default=1.0),
            f"Scale of the type's aligning moment curve. {_TIRE} -> record +0x2c; missing: 1.0 (error logged). "
            '0x424080: moment = the curve x this x k up to k = 1, above it x clamp(2.83 k - 2, 1, 5), k = wheel load x '
            "0.00025, plus the lateral force's camber term x 0.15, x the wheel's grip factor of SectionWidth (+0x10c). "
            "The four wheels' moments, by magnitude, damp the yaw rate (0x4280d0: their sum / the yaw inertia, against "
            'the yaw rate); the front two most likely drive the steering force feedback (0x416c90, not traced).',
        ),
        _k(
            'SlipRatio',
            IniFloat(default=1.0),
            f'{_TIRE} -> record +0x108; missing: 1.0 (error logged). The friction circle (0x427c50, every step of the '
            "tyre forces): when the combined force of the tyre is above the road's static friction (the wheel's +0x88) "
            'x the load, both forces are scaled by sqrt(0.99 x the sliding friction (+0x8c) x load / the force) and '
            "the aligning moment by sliding friction x load / force; then, below 18 m/s (65 km/h: |the car's speed "
            "over the ground|, +0xc3c of HCVehicle_Update 0x424f70) with a slip ratio (the wheel's +0x20 not 0), the "
            'lateral force is multiplied by the slip ratio curve (0x427ab0) to the power of this, the longitudinal '
            'force by the curve^0.25 and the moment by the curve (skipped when 0x414160 is true: no object at the '
            "car's +0x1f34, or one whose virtual +0x2c and 0x4afdb0 both answer 0; not traced). The curve: 1 from -5 % "
            'to 15 % slip, then 0.65 at 100 %, 0.25 at 800 %, max(2 / slip, 0.0625) above; braking: 0.22 just below -5 '
            '% rising to 0.875 at -20 %, then 0.875 - 0.375 x |slip|, 0.5 at -100 % (the slip ratio stops there). '
            'Higher makes a spinning or locked wheel lose more grip sideways.',
        ),
        _k(
            'MaxRenderTravelUp',
            IniFloat(default=0.0762, unit='m'),
            f'How far the drawn wheel moves up, m. {_TIRE} -> record +0x34; missing: 0.0762 (3 in, error logged). '
            "0x42c5b0 clamps the drawn wheel's suspension offset (the wheel's +0xfc) to "
            'MaxRenderTravelDown..MaxRenderTravelUp. Shipped: 0 in most files (the drawn wheel never above its rest).',
        ),
        _k(
            'MaxRenderTravelDown',
            IniFloat(default=-0.1524, unit='m'),
            f'How far the drawn wheel moves down, m (negative). {_TIRE} -> record +0x30; missing: -0.1524 (6 in, error '
            'logged); see MaxRenderTravelUp.',
        ),
        _k(
            'TractionCoefft',
            IniFloat(default=0.4),
            f'{_TIRE} -> record +0x10c; missing: 0.4 (error logged). The wheel spin, every step of the tyre forces for '
            'a wheel on the ground with a load (0x427dc0): a driven wheel in gear is first turned towards the '
            "engine's speed (its angular acceleration +0xa8 = (engine speed / (the axle's final ratio x gear ratio) - "
            'its rotation) x 30, 0x4295e0), then pulled back towards its rolling speed by k of the difference: k = 1 '
            "(it rolls with the road) while the tyre's combined force (lateral and longitudinal) is at most this x "
            "the road's static friction (the wheel's +0x88: the surface's static grip x the width factor clamped to "
            '0.95..1.05 x PeakFriction, HCVehicle_Update 0x4252a0) x the wheel load; above it k = this x the sliding '
            "friction (+0x8c, the same of the surface's sliding grip) x the load x the slip ratio curve (0x427ab0, see "
            "SlipRatio) / the force; k x 0.3 for a wheel whose bit of the car's mask +0x1f10 is set (set by 0x4c2fc0 "
            "on a hit of the wheel; most likely a spike strip's puncture). Higher keeps the wheels rolling with the "
            "road (less wheelspin and locking), lower lets them spin up or lock sooner. The force is the tyre's own "
            'before the friction circle (0x427c50): its lateral force (the curve at its slip angle) and its drive, '
            'brake and rolling resistance forces. In a corner the lateral force counts too, so the same throttle '
            'spins the driven wheels sooner than in a straight line. A grippier lateral curve (ForceScale, TypeCode, '
            'the width) gives the same lateral force in the same corner at the same speed (at a smaller slip angle), '
            "so it spins them no sooner there: only when the car corners harder with it, or past the road's friction, "
            'where the curve asks for more than the friction circle lets through (a wide tyre: x up to 1.5 against the '
            "friction's x 1.05). A higher static friction raises the threshold: PeakFriction above its floor, and "
            'ForceScale on a tyre at the floor (it raises the floor) (all derived from the formulas, not observed). '
            'The drive force is the torque through the gears / the rolling radius whatever the spin (0x4295e0; 0 '
            "while the wheel turns faster than the engine's speed through the gears); the spin changes the "
            'acceleration through the engine speed (the fastest wheel with a drive share, 0x4290c0: the torque curve, '
            'the rev limit) and, while the tyre slides below 18 m/s, the slip ratio curve of the friction circle (the '
            "longitudinal force x curve^0.25, the lateral x curve^SlipRatio; the wheel's slip ratio +0x20 = (rotation "
            'x rolling radius - speed) / speed, 0 while the difference is at most 0.25 m/s, HCVehicle_TyreForces '
            '0x426600). The spin and the friction circle run while the global byte 0x7221ed is set (most likely the '
            "race running: while it is clear the cars' velocities are zeroed, 0x42534f). Shipped in one file "
            '(tsuv/car.ini, 2.0); the others take 0.4.',
        ),
        _not_read('NominalPressure', IniFloat()),
    ]


_BRAKE = 'CarIni_ReadBrake 0x422060'


def _brake_keys(which: str):
    return [
        _k(
            'attach',
            IniInt(),
            'Which brake record the section fills: 10 = front (HCVehicle +0x5b8), any other value = rear (+0x5c8); the '
            'section name does not decide it (CarIni_Load 0x422bd0). Each brake section adds 8 kg to the mass.' + _REQ,
        ),
        _not_read('basename'),
        _not_read('displayname', why=_DISPLAYNAME),
        _not_read('Mass', IniFloat(), 'the exe reads `Mass` in [basic] only'),
        _not_read('Efficiency', IniFloat()),
        _not_read('Thickness', IniFloat()),
        _not_read('BrakeType', IniInt()),
        _k(
            'BrakeMaterialType',
            IniInt(),
            f'{_BRAKE} -> brake record +4: the factor of the brake torque (0x424950): 0 -> 0.85, 1 -> 0.9, 2 -> 0.95, '
            '3 and any other value -> 1.0. Shipped: 2, 3.' + _REQ,
        ),
        _k(
            'BrakeDiameter',
            IniInt(unit='mm'),
            f'Disc diameter, mm. {_BRAKE} -> record +8 in m (x 0.001). Brake torque (0x424950, above 1 m/s wheel '
            'speed) = the material factor x (diameter in m / 2)^2 x pi x 16.31013 x 2500 x the brake input; the rev '
            'limit of the driven wheels (0x427dc0) brakes them through it too.' + _REQ,
        ),
        _k(
            'ABS',
            IniInt(),
            f"Anti-lock brakes, 0 / 1 (any non-zero value acts). {_BRAKE} -> record +0xc. With it the foot brake's "
            'torque is capped at sqrt((static friction x load)^2 - lateral force^2) x the rolling radius and the wheel '
            'kept at its rolling speed (no locking; 0x424950, as every brake below 0.25 m/s); without it a front '
            "wheel's braking force is x (1 - (4 x min(|slip angle|, 0.25 turn))^0.15) instead of x cos(slip "
            'angle).' + _REQ,
        ),
    ]


_CAR_INI_SECTIONS = [
    _section('basic', 'basic', _CAR_BASIC_KEYS, 'Body, aerodynamics, steering, drive layout and suspension'),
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
        "Front end text ids of the car's figures; not read (the front end takes them from Cars.ini)",
    ),
    _section('engineblock', 'engineblock', _CAR_ENGINE_KEYS, 'Engine: rpm range, torque curve, inertia'),
    _section('transmission', 'transmission', _CAR_TRANSMISSION_KEYS, 'Gearbox'),
    _section('rearend', 'rearend', _CAR_REAREND_KEYS, 'Final drive'),
    _section('tire_rear', 'tire_rear', _tire_keys('rear'), 'Rear tyres (record by `attach`)'),
    _section('tire_front', 'tire_front', _tire_keys('front'), 'Front tyres (record by `attach`)'),
    _section('brake_rear', 'brake_rear', _brake_keys('rear'), 'Rear brakes (record by `attach`)'),
    _section('brake_front', 'brake_front', _brake_keys('front'), 'Front brakes (record by `attach`)'),
    _section(
        'horn',
        'horn',
        [
            _k(
                'dbAudio',
                IniString(max_length=32),
                'Horn sound code. CarIni_Load 0x422bd0 reads it (31 characters kept; missing: error logged, not '
                'required) and keeps it in HCVehicle +0x5dc (+0x5d8 = 1) unless empty or `NULL`. In no shipped file.',
            )
        ],
        'Horn sound (not in the shipped files)',
    ),
    _section('skins', 'Skins', [_not_read('NumberSkins', IniInt())], 'Not read'),
    _section(
        'audio',
        'audio',
        [
            _k(
                'enginetype',
                IniInt(),
                "Engine sound type. The sound setup 0x51b990 reads it from the car's car.ini (whatever the role): for "
                "every car of a race of 2 or more cars, the opponents' engine sounds (format `%soppbnk.viv`, `genopp` "
                "on failure; a missing key keeps the previous car's value), and for each local player's car into "
                '0x7a0c6c (missing: 0) -> EngineAudio_Load 0x4355e0.',
            ),
            _k(
                'horntype',
                IniInt(default=99),
                'Horn sound type. The sound setup 0x51b990 reads it from car.ini for every car; missing: 99. Below 16 '
                'a name of the table 0x7935f8, else (or when that bank fails to load) `genhorn.bnk`.',
            ),
        ],
        'Sounds (read by the sound setup, not the physics)',
    ),
    _section('render', 'render', [_not_read('vehicletype', IniInt())], 'Not read'),
    _section('addon', 'addon', [_not_read('num', IniInt()), _not_read('addon01')], 'Not read'),
]


class Nfs6CarIni(IniFile):
    """`Cars/<car>/car.ini`: the car's physics (the local players' cars, traffic)"""

    ini_role = (
        "`car.ini`: CarIni_Load 0x422bd0 with role 0 (the local players' cars, 0x4c9690, a player's police car too; "
        'the cars of race records with +4 set, 0x4c9ae0, most likely network players) or role 4 (0x4c907b: randomly '
        'picked cars, most likely traffic, whose folders have only car.ini); the sound setup reads its [audio] for '
        'every car'
    )

    @property
    def schema(self) -> Dict:
        return {
            **super().schema,
            'block_description': f'NFS Hot Pursuit 2 PC car physics, {self.ini_role}. HCVehicle_Load 0x415030 reads '
            "no file when 0x4de9f0 finds a block for the car's slot (0x189 dwords over the car's +4..+0x627, every "
            "value of these files, from a message of type 0xc, 0x4dd6c8; most likely a network car's physics: not "
            "traced); else CarIni_Load 0x422bd0 picks the file by the car's role: car_hp.ini for role 1 or with the "
            'launch option `-hp` (0x83a5f4), car_cop.ini for role 3 or with `-cop` (0x83a5f8), carracer.ini for role '
            '2, car.ini otherwise; the four files are read by the same code. Sections read in order: [basic] '
            '(0x420020), [engineblock] (0x4218b0), [transmission] (0x421120), [rearend], [brake_front] / [brake_rear] '
            '(0x422060), [tire_front] / [tire_rear] (0x4222c0), a failed one skipping the rest; then [horn]; [audio] '
            'by the sound setup (0x51b990, always from car.ini). INI rules: `resources/eac/ini.py` `parse_ini` (EA '
            'CINI parser 0x5b5180: no comment syntax, keys ignoring case, the first of repeated sections)',
        }

    Fields = ini_fields_class(_CAR_INI_SECTIONS)


class Nfs6CarHpIni(Nfs6CarIni):
    ini_role = (
        "`car_hp.ini`: role 1 (a local player's car whose race record +0x40 is 0x10; the starting grid labels such a "
        'record "NFS" + text 0x2dd, 0x503c1a: most likely the NFS Edition), or every car with the launch option `-hp` '
        '(0x83a5f4)'
    )
    Fields = ini_fields_class(_CAR_INI_SECTIONS)


class Nfs6CarCopIni(Nfs6CarIni):
    ini_role = (
        '`car_cop.ini`: role 3 (0x4ca0e0 for a race record with +8 set and no local player: most likely the AI '
        'police), or every car with the launch option `-cop` (0x83a5f8) unless role 1 or `-hp`'
    )
    Fields = ini_fields_class(_CAR_INI_SECTIONS)


class Nfs6CarRacerIni(Nfs6CarIni):
    ini_role = (
        '`carracer.ini`: role 2 (0x4c97d0: race records with none of +0, +4, +8 set, put at their grid slot with a '
        'skill from the difficulty: most likely the AI racers)'
    )
    Fields = ini_fields_class(_CAR_INI_SECTIONS)


# ---------------------------------------------------------------------------------------------------------------------
# vehicle.ini
# ---------------------------------------------------------------------------------------------------------------------

_VR = 'Cars_ReadCarsIni 0x42f240'


def _skin_keys(with_color: bool = True, numbered: bool = False):
    """[skinNN] (`numbered`: the record constructor 0x42f130 presets some fields), [skinhp], [skincop]"""

    def preset(value):
        return (value, f' Missing: {value} (record constructor 0x42f130).') if numbered else (None, '')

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
                'Colour name of the skin: one of the 13 names of the table 0x662258 (black, blue, red, yellow, white, '
                'silver, gold, purple, green, brown, orange, light blue, light green; codes 0..12, exact case); '
                f'another name or none: -1. {_VR} -> skin +0 (0x4a7f50). Used by 0x430610: the colour code a racer '
                'keeps at +0x16c (0x4c9690), passed as a bit mask (0x4a8010) to 0x524c40 by 0x4aac10 / 0x4c1c90 (most '
                'likely the colour the cop radio names: not traced); by 0x430650 (0x4c9db0): a skin of the wanted '
                'colour, random among several; the front end list 0x4df430 shows only skins with a code (0x44c390 '
                'shows every skin).',
            )
        )
    keys += [
        _k(
            'specular_red',
            IniInt(),
            f'Paint specular colour, red 0..255. {_VR} reads a skin only when it has this key (skinNN: the skins end '
            'at the first without it); Vehicle_SetSkinLighting 0x431d30: / 255 -> car +0x82c; 0x412f00: '
            'gPaintSpecularColour = min(specular / 255 + specular_sun_intensity / 255 x the lighting.ini sun colour / '
            '255, 1) per channel, the paint highlight colour of the vehicle shaders.',
        ),
        _k(
            'specular_green',
            IniInt(default=green),
            'Paint specular colour, green 0..255 (see specular_red).' + green_text,
        ),
        _k('specular_blue', IniInt(default=blue), 'Paint specular colour, blue 0..255.' + blue_text),
        _k(
            'specular_paint_exponent',
            IniFloat(default=paint),
            'Specular exponent of the paint -> car +4 (Vehicle_SetSkinLighting 0x431d30) -> gPaintLightConstants.y: '
            'the exponent of the gPaintSpecularColour highlight of EASVehiclePaint and EASVehicleGeneric.' + paint_text,
        ),
        _k(
            'specular_glass_exponent',
            IniFloat(default=glass),
            'Specular exponent of the glass -> car +8 -> gGlassLightConstants.y (EASVehicleGlass, white highlight).'
            + glass_text,
        ),
        _k(
            'specular_rubber_exponent',
            IniFloat(default=rubber),
            'Specular exponent of the rubber -> car +0xc -> gRubberLightConstants.y (EASVehicleRubber, white '
            'highlight).' + rubber_text,
        ),
        _k(
            'specular_sun_intensity',
            IniInt(default=0),
            'Sun share of the paint specular, 0..255: / 255 -> car +0x83c (added as intensity x the sun colour, see '
            'specular_red); missing: 0.',
        ),
        _k(
            'addons_enable',
            IniInt(default=0),
            'Shows the add-on geometries (`ADDON_` names) with this skin, 0 / 1 (0x430190 -> 0x42eb60: only among the '
            'first geomdata.ini `geomnum` geometries).',
        ),
        _not_read('addons_enabled', IniInt(), 'a misspelling of addons_enable'),
        _not_read('m_price', IniInt(), 'the exe reads `paintcost`'),
    ]
    return keys


_PAINT_KEYS = [
    _k(
        'paintname',
        IniString(max_length=79),
        f'Text id of the paint name (kTxt...). {_VR} reads [paintcolorN] only for a skin it reads (same N); missing: '
        'name id 0x325, swatch 0xffa000a0, cost 100.',
    ),
    _k(
        'painta',
        IniInt(default=0),
        "Swatch alpha 0..255 (the menu's paint swatch, ARGB: 0x44c390, 0x4df430). In a race the swatch's RGB at full "
        "alpha (vehicle +0xfd8) is the racer's colour of 0x473d20 (most likely the HUD marker: not traced).",
    ),
    _k('paintr', IniInt(default=0), 'Swatch red 0..255.'),
    _k('paintg', IniInt(default=0), 'Swatch green 0..255.'),
    _k('paintb', IniInt(default=0), 'Swatch blue 0..255.'),
    _k(
        'paintcost',
        IniInt(),
        "Paint price (most likely: no reader of the skin's +0xc found). Non-zero replaces 100; 0 keeps 100; missing: "
        'the value of the previous paintcost read by Cars_ReadCarsIni (its local is never initialised; before the '
        "first one, the stack's). In no shipped file.",
    ),
    _not_read('m_price', IniInt(), 'the exe reads `paintcost`'),
]

_GLOW = 'VehicleLightGlow_ReadGlows 0x430900'
_GLOW_KEYS = [
    _k(
        'glow_sizex',
        IniFloat(unit='m'),
        f'Glow sprite width, m. {_GLOW} -> glow +0xc (missing: not set by the glow constructor). The quad spans x from '
        '-glow_sizey / 2 by glow_sizex and z from -glow_sizex / 2 by glow_sizey (0x430b1e): centred only with equal '
        'sizes, as every shipped glow.',
    ),
    _k('glow_sizey', IniFloat(unit='m'), 'Glow sprite height, m -> glow +0x10; see glow_sizex.'),
    _k('glow_red', IniInt(default=0), 'Colour, red 0..255.'),
    _k('glow_green', IniInt(default=0), 'Colour, green 0..255.'),
    _k('glow_blue', IniInt(default=0), 'Colour, blue 0..255.'),
    _k('glow_alpha', IniInt(default=0), 'Opacity 0..255 (also / 255 at +0xe8).'),
    _k(
        'glow_flashfreq',
        IniFloat(default=0.0, unit='s'),
        'Seconds a glow stays shown, then hidden, in turn (0x540ac0: the frame counter 0x7221dc / 60 against the last '
        'turn; restarted when its group is switched, 0x431090); 0 or less: steady. -> glow +0 (missing: 0). Cop lights '
        '0.1..0.13.',
    ),
    _k(
        'glow_fadeonangle',
        IniInt(default=0),
        f"No effect: {_GLOW} sets glow +0xe4 when non-zero, but 0x430fa0 overwrites +0xe4 with its group's flag before "
        'every draw (0x540ac0): brakelights, headlights, reverselights fade with the angle on a quad fixed to the car, '
        'coplights face the camera. In no shipped file.',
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
                'Number of glows of the group. VehicleLightGlow_ReadGroup 0x430cf0 reads attach_bone1.. and '
                "attach_glow1.. up to it; at most 7 (an 8th glow's bone index lands on attach_glow1's slot, 0x430cf0 / "
                '0x430eb0); attach_glow is not checked against [lightglows] glow_num.',
            ),
            _k(
                'attach_bone',
                IniArray(IniString(max_length=255), 8, 'attach_bone%d', first_index=1),
                "Skeleton bone of each glow: Root.<name> looked up, exact case, in the exe's 45 car bone names "
                "(0x692c20, 0x42eee0: LIGHT_TAIL_LEFT1, LIGHT_REVERSE1, LIGHT_COP_B...); a bone the car's skeleton "
                "lacks: bone 0 (Root.Root, the car's origin); a name not in the table: undefined. Missing: "
                'unknown.bone (not in the table).',
            ),
            _k(
                'attach_glow',
                IniArray(IniInt(), 8, 'attach_glow%d', first_index=1),
                'Index of the [lightglowN] each glow draws (missing: 0).',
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
                f'{_VR} -> car record +0x4c4 (missing: 40, record constructor 0x42f130); Vehicle_SetSkinLighting -> '
                "car +0x814 -> gPaintLightConstants.z: the exponent of EASVehiclePaint's second highlight, "
                'gHotSpecularColour (also gGlassLightConstants.z, which the glass shader does not read). '
                'gHotSpecularColour (0x413670): the paint specular colour moved towards a target (0.1 per update to 1, '
                'or to 0 in the front end or when [car +0x6e8] +0x248 is 4: not traced) by min(light level + 0.2, 1) '
                'above a light level (+0x81c) of 0.2, else not at all. Shipped: 55 in every racer and cop file; '
                'traffic files have none (40).',
            ),
            _k(
                'fresnel_scaler',
                IniFloat(default=3.0),
                f'{_VR} -> car record +0x4c8 (missing: 3, record constructor 0x42f130); Vehicle_SetSkinLighting -> car '
                '+0x810 -> the w of gPaintLightConstants, gGlassLightConstants and gRubberLightConstants, which no '
                'EASVehicle* shader of EAGL/eaglrm.o reads: no effect found.',
            ),
            _k(
                'wheelAnimSpeed',
                IniFloat(default=2.5),
                f'Limit of the drawn wheel spin, turns per second. {_VR}; missing: 2.5. Every frame 0x41a580: the '
                "front wheels' drawn angle (car +0x658) turns by wheel 0's +0x9c, the rear ones' (+0x654) by wheel 3's "
                "+0x9c (most likely the wheels' angular speeds: not traced), x 1 / (2 pi), clamped to +/- "
                'wheelAnimSpeed, x the frames elapsed / 60, at most 0.5 turn per update. 0: the drawn wheels do not '
                'turn. Shipped: clkgtr 0.5.',
            ),
        ],
        'Shading constants',
    ),
    _section(
        'splatshadow',
        'splatshadow',
        [
            _k(
                'scale',
                IniFloat(default=0.75),
                f"Scale of the car's shadow. {_VR} -> car record +0x4c0 (missing: 0.75, record constructor 0x42f130); "
                "0x432040: the shadow's half sizes = the car box's (bounds.ini boundsnormal) half width and length x "
                'this.',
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
                f'{_VR} -> car record +0x468; missing: 0. No effect: its only reader (0x430200) is never called. In no '
                'shipped file.',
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
                'Swing limit of the damaged trunk lid (bone DAMAGE08, most likely the lid), x 1/360 (most likely '
                f'degrees: not traced). {_VR}; missing: 0. Once damage zone 7 is over 0.9 of its maximum (0x42bba0), '
                "0x419f80 swings an angle between 0 and this with the car's accelerations, turning DAMAGE08 "
                '(0x42c510). 0: no swing. Needs the visual damage (see disabled).',
            ),
            _k(
                'bouncehood',
                IniFloat(default=0.0),
                'Swing limit of the damaged hood (bone DAMAGE02, most likely the hood), x 1/360 (most likely degrees: '
                f'not traced). {_VR}; missing: 0. Once damage zone 0 is over 0.7 of its maximum (0x42bba0), 0x41a270 '
                "swings an angle between 0 and this with the car's accelerations, turning DAMAGE02 (0x42c560). 0: no "
                'swing. Needs the visual damage (see disabled).',
            ),
            _k(
                'disabled',
                IniInt(default=0),
                f'Non-zero: no visual damage (VehicleDamage_Init 0x42d390 skipped, 0x42b5cd). {_VR}; missing: 0. The '
                "visual damage also needs graphics detail 3 or 4 (the front end counts as 3; 0x431280) and the car's "
                'animbank.o (0x42d340).',
            ),
        ],
        'Visual damage (the first [damage] section: cl55amg has two)',
    ),
    _section(
        'wheel_front',
        'wheel_front',
        [
            _k(
                'renderoffset',
                IniFloat(default=0.0, unit='m'),
                'Vertical offset of the drawn front wheels and front brakes, m (bones WHEEL_FRONT_LEFT / RIGHT, '
                f'BRAKE_FRONT_LEFT / RIGHT). {_VR}; missing: 0. Every frame 0x42c210 / 0x42c5b0 move these bones along '
                "their steering axis (y, up) by the wheel's suspension value (the wheel's +0xfc clamped to its travel: "
                'not traced; 0 in the front end) + this.',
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
                'Vertical offset of the drawn rear wheels and rear brakes, m (bones WHEEL_REAR_LEFT / RIGHT, '
                f'BRAKE_REAR_LEFT / RIGHT). {_VR}; missing: 0. Every frame 0x42c210 / 0x42c5b0 move these bones along '
                "their steering axis (y, up) by the wheel's suspension value (the wheel's +0xfc clamped to its travel: "
                'not traced; 0 in the front end) + this.',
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
                "Non-zero: the driver plays animation 0x1631b instead of 0x16317 when the car's +0x630 byte changes "
                '(0x42e6b0; the byte whose 0 turns the reverse light glows on, 0x42c040), as on a mirrored track '
                '(0x536270(6) = 2 or 3: most likely the track direction option, not traced). It does not move the '
                f"driver: the seat is the skeleton's PLAYER bone. {_VR} -> car record +0x47c -> driver +0x30 "
                '(0x42b710, 0x42e3b0). Shipped: hsvcgts, ts50.',
            )
        ],
        'Driver model',
    ),
    _section(
        'vehicletype',
        'vehicletype',
        [_not_read('type', why="no `vehicletype` string; TailsLab's car export reads it for lighting.json")],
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
            'description': f'Paint skins `[skin00]`..`[skin19]` ({_VR}): read in order up to the first without '
            'specular_red (later ones are not read). The car record keeps 20 (0xc dwords each, +0x40) and their count '
            '(+0x3c); a car of Cars.ini traffic false without a skin, other than the car at index 7 (crnvic), gets a '
            "count of 1 (skin 0 with the record constructor's values). Skin ids 15 and 16 are the cop and hp skins "
            'wherever a skin is looked up (0x430120, 0x430610, skincop.fsh / skinhp.fsh 0x433010): [skin15] and '
            '[skin16] are read but never used.'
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
        {'description': 'Front end paint swatches `[paintcolorN]`, read for each skin read (same N).'},
    ),
    _section(
        'skinhp',
        'skinhp',
        _skin_keys(),
        'Skin id 16: `skinhp.fsh` of `skin.viv` (0x433010) with these values (0x430120); read when it has '
        "specular_red (flag at car record +0x400; color_id missing: -1). The flag also lists the car's vehicle id + "
        '0x26 (its hp version, most likely the NFS Edition of car_hp.ini: not traced) in the front end car list '
        '0x44a8b0',
    ),
    _section(
        'skincop',
        'skincop',
        [k for k in _skin_keys(with_color=False)],
        'Skin id 15: `skincop.fsh` (0x433010), drawn with the CopDriver model (0x42e3b0); read when it has '
        "specular_red (flag at car record +0x434, which also lists the car in the front end's cop list, 0x44a8b0); "
        'no colour name',
    ),
    _section(
        'lightglows',
        'lightglows',
        [_k('glow_num', IniInt(), f'Number of [lightglowN] sections read ({_GLOW} -> +0x44).')],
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
        {'description': f'Glow sprites `[lightglow0]`.. ({_GLOW}, VehicleLightGlow_Load 0x4307c0), up to glow_num.'},
    ),
    _light_group('brakelights', 'brakelights', 'Brake light glows (group 0, facing back)'),
    _light_group('coplights', 'coplights', 'Police light glows (group 1)'),
    _light_group('headlights', 'headlights', 'Head light glows (group 2, facing forward)'),
    _light_group('reverselights', 'reverselights', 'Reversing light glows (group 3, facing back)'),
]


class Nfs6VehicleIni(IniFile):
    block_description = (
        'NFS Hot Pursuit 2 PC `Cars/<car>/vehicle.ini`: shading, skins and paint swatches, '
        'visual damage, wheel drawing, light glows. Read by Cars_ReadCarsIni 0x42f240 (after Cars.ini, for every '
        'car) into the car record (0x4cc bytes) and by VehicleLightGlow_Load 0x4307c0'
    )

    Fields = ini_fields_class(_VEHICLE_INI_SECTIONS)


# ---------------------------------------------------------------------------------------------------------------------
# Cars.ini
# ---------------------------------------------------------------------------------------------------------------------

_CR = 'Cars_ReadCarsIni 0x42f240'
_CARS_KEYS = [
    _k(
        'name',
        IniString(max_length=12),
        f'Car folder name (`Cars/<name>/`). {_CR} -> car record +4 (strcpy). The record keeps 12 bytes for it: '
        "mfrname's text id is written at +0x10 after the copy, so at most 11 characters are usable (a longer name runs "
        "into that id's bytes and every path built from it breaks; shipped: at most 8). Used for the paths of "
        "bounds.ini, vehicle.ini (0x42fca0, 0x42f240) and of the car's files through the vehicle's +0xf7c (0x42fe60, "
        '0x42b2b0: car.ini, geomdata.ini, animbank.o...); 0x430340 finds a car by it (_stricmp 0x5c6fb0).',
    ),
    _k(
        'mfrname',
        IniString(max_length=79),
        'Text id of the maker (kTxt...) -> record +0x10 (0x547900: `kEnum<n>` or a kText / kTxt / kMenu name of the '
        "table 0x6a6918, else -1). Missing: the buffer still holds name's value, looked up again (-1 unless it is a "
        "text id). Shown by the front end's car info (0x44beb0 via 0x430400).",
    ),
    _k(
        'displayname',
        IniString(max_length=79),
        "Text id of the car name -> +0x14 (0x547900 as mfrname). Missing: mfrname's text is looked up again (its id). "
        'Read by 0x42fea0 (-1 for an unknown car) and the car info 0x44beb0 (0x430460).',
    ),
    _k(
        'class',
        IniInt(default=-1),
        'Car class 1..5 -> +0x1c as class + 0x25; missing: -1. Shipped: 1 (exotics) .. 5 (Elise class and traffic 4).',
    ),
    _k(
        'traffic',
        IniString(max_length=24),
        'Traffic car when the value contains `true` (strstr, case-sensitive) -> record +0x20. Random traffic picks '
        'among these cars (0x4c8ee8); they get no driver model (0x42b623).',
    ),
    _k(
        'price',
        IniInt(default=0),
        "Price -> +0x24; 0 on a racing car (not traffic): owned from the start (the profile's car flag).",
    ),
    _k(
        'nfsprice',
        IniInt(default=0),
        "Price of the car's other versions -> +0x28; values up to 2000 (negative, missing) become 2000. The shop "
        'charges max(price, nfsprice) for car ids 0x26..0x55 (the first 24 records again, 0x4494e0) and price for ids '
        "below 0x26, from the same balance (profile +0x1c48: 0x44c960, 0x44c610). 'NFS points' is the key's name (not "
        'traced).',
    ),
    _k(
        'stat0to60ID',
        IniString(max_length=79),
        "Text id of the 0-60 figure -> +0x2c. Missing: the previous key's text (displayname) is looked up again, so "
        "its id; -1 only when that text is no text id. The front end's car info (0x44beb0, 0x42ff60) shows it first; "
        'id 0 (kTxtNULL) hides the line.',
    ),
    _k(
        'statTSID',
        IniString(max_length=79),
        "Text id of the top speed -> +0x30. Missing: the previous key's text again. Car info 0x44beb0: shown while "
        'GameRules option 0x2c (0x536270) is 0, statTSKPHID otherwise; id 0 hides the line.',
    ),
    _k(
        'statTSKPHID',
        IniString(max_length=79),
        "Text id of the top speed in km/h -> +0x34. Missing: the previous key's text again. Car info 0x44beb0: shown "
        'while GameRules option 0x2c (0x536270) is non-zero; id 0 hides the line.',
    ),
    _k(
        'statHPID',
        IniString(max_length=79),
        "Text id of the power -> +0x38. Missing: the previous key's text again. Car info 0x44beb0: last line; id 0 "
        'hides it.',
    ),
]


class Nfs6CarsIni(IniFile):
    block_description = (
        'NFS Hot Pursuit 2 PC `Cars/Cars.ini`: the car list. Cars_ReadCarsIni 0x42f240 reads '
        '[car0], [car1].. while the section has `name` (the first gap ends the list) into car records of 0x4cc '
        "bytes, then each car's bounds.ini and vehicle.ini. The comment says the list must match GameRules.h"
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
                    'description': 'The cars `[car0]`.., read in order up to the first without `name`. The table '
                    'holds 64 records: a 65th section overwrites what follows it (VehicleManager +0x13308). Car ids '
                    '0..0x55 of the profile, the shop and GameRules map to records by 0x4494e0 (0x26..0x3d and '
                    '0x3e..0x55 are the first 24 records again, their hp and cop versions); index 7 (shipped: crnvic) '
                    "gets no default skin (0x42fc48) and the front end's car list skips it except in the cop list "
                    '(0x44a993)'
                },
            )
        ]
    )


# ---------------------------------------------------------------------------------------------------------------------
# bounds.ini, geomdata.ini, damage.ini, lod.ini
# ---------------------------------------------------------------------------------------------------------------------


def _bounds_keys(base: int):
    names = ['min_x', 'min_y', 'min_z', 'max_x', 'max_y', 'max_z']
    return [
        _k(
            n,
            IniFloat(unit='m'),
            f'Box {n.replace("_", " ")}, m, car space (X across, Y up, Z along the car) -> car '
            f'record +0x{base + 4 * i:x}; unset when the file or key is missing.',
        )
        for i, n in enumerate(names)
    ]


class Nfs6BoundsIni(IniFile):
    block_description = (
        "NFS Hot Pursuit 2 PC `Cars/<car>/bounds.ini`: the car's bounding boxes, read by "
        'Cars_ReadBounds 0x42fca0 (only when the file exists) into the car record'
    )

    Fields = ini_fields_class(
        [
            _section(
                'boundsnormal',
                'boundsnormal',
                _bounds_keys(0x488),
                "The car's box (renderer +0xf8c / +0xf98, 0x42b2b0). max_x, max_y, max_z are the rigid body's half "
                "sizes (each at least 0.25; min unused: a box symmetric about the car's origin): its inertia with "
                'BodyShape (0x415570), radius and corners (RigidBody_Setup 0x4439c0 via 0x414550). The whole box '
                'places the 10 damage zones (0x42d390 -> 0x42db40), (max - min) / 2 sizes the splat shadow (x and z x '
                "[splatshadow] scale, 0x432040) and the view test's sphere (largest half size, 0x42ba50), and offsets "
                "the front end's mirrored car (0x44d440)",
            ),
            _section(
                'boundsaddon',
                'boundsaddon',
                _bounds_keys(0x4A0),
                'Box with the add-ons, most likely (shipped: 9 cars have a higher max_y and lower min_z here). Copied '
                'to the renderer +0xfa4 / +0xfb0 (0x42b2b0); no reader of it found',
            ),
        ]
    )


_GEOM = 'VehicleGeom_ReadGeomData 0x42e880'


class Nfs6GeomDataIni(IniFile):
    block_description = (
        'NFS Hot Pursuit 2 PC `Cars/<car>/geomdata.ini`: per geometry of the car model '
        f'(`car.viv` `car.o`) its levels of detail and damage zone. {_GEOM} reads one section per geometry of the '
        'model, named as the geometry (`ALPHA_OPAQUE_HOODShape`, `...~EASVehicleGlass`), and takes the blending '
        'from the name (ALPHA_TRANS 2, ALPHA_ADD 4, else 1; ADDON_ | 8; GEOM_STEERINGWHEEL). The name tests are '
        'case-sensitive (strstr: `MIDLOD_STEERINGWHEELShape` is an ordinary geometry). A GEOM_STEERINGWHEEL geometry '
        "is drawn, whatever the level of detail, only while the vehicle manager's +0x13d90 is set (most likely the "
        'front end) and hidden otherwise (0x432450)'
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
                        f"Number of geometries. {_GEOM} -> +0x738 (0 when missing). The read loop takes the model's "
                        'count; geomnum bounds the add-on switch 0x42eb60 (a skin with addons_enable, 0x430190): '
                        'ADDON_ geometries past geomnum stay hidden. The table holds 77 records (0x738 / 0x18), '
                        'checked by neither loop. Shipped: the number of geometry sections.',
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
                                "Non-zero: byte +0x16 of the geometry's record set (0x42e880). No reader found; 'the "
                                "geometry has a damaged version' is the key's name. Shipped: 1 on 191 of 1039 "
                                'geometries.',
                            ),
                            _k(
                                'lodon',
                                IniFloat(default=100.0),
                                'Highest level of detail at which the geometry is drawn: drawn while lodoff < L <= '
                                "lodon (0x432450; its flags must also be in the pass, render +0x844). L, the car's "
                                'level (0x432500): 100 x (1 - camera distance / D), D = 100 m (graphics detail 1..4) '
                                'or 50 m (0), at most 100 (65 at graphics details 0 and 1, 25 in environment maps), at '
                                'least 1, +10 (max 100) when 0x4141d0 says so; 100 in the front end. Derived from the '
                                'formula: with D = 100 m, L is 65 at 35 m, 50 at 50 m, 10 at 90 m; at graphics details '
                                '0 and 1 the geometries with lodoff 65 are never drawn. Default 100. Shipped: 100 '
                                '(full detail), 75, 65, 50.',
                            ),
                            _k(
                                'lodoff',
                                IniFloat(default=0.0),
                                'Level of detail at or below which the geometry is not drawn (drawn while lodoff < L '
                                '<= lodon, see lodon). Default 0 (L is at least 1: never hidden). Shipped: 0, 10, 50, '
                                '65, 75.',
                            ),
                            _k(
                                'damagezoneid',
                                IniInt(default=-1),
                                'Damage zone of the geometry -> record +0x10 (default -1). No reader found. The car '
                                'has 10 damage zones (VehicleDamage_Init 0x42d390); shipped: -1 or 0..9 '
                                '(ALPHA_OPAQUE_TRNKShape 7).',
                            ),
                            _not_read('type', why='no reader of `type` in geomdata.ini'),
                        ],
                        'Geometry name as in the model',
                    ),
                    r'(?!geomdata$).+',
                    lambda i: f'geometry{i}',
                    'Geometries',
                ),
                {'description': f'One section per geometry ({_GEOM}): lodon / lodoff / damage of each'},
            ),
        ]
    )


class Nfs6DamageIni(IniFile):
    block_description = (
        'NFS Hot Pursuit 2 PC `Cars/<car>/damage.ini`. Not read: VehicleDamage_Init 0x42d390 '
        'formats its path and never opens it (10 damage zones are built in)'
    )

    Fields = ini_fields_class(
        [_section('damage', 'damage', [_not_read('zonenum', IniInt(), 'the file is never opened')], 'Not read')]
    )


class Nfs6LodIni(IniFile):
    block_description = (
        'NFS Hot Pursuit 2 PC `Cars/<car>/lod.ini` (15 cars have one, all empty). Not read: no code builds this path '
        "(the only LOD.ini, `EAGL/LOD.ini`, holds the effects of each graphics detail). The car's levels of detail "
        "are geomdata.ini's lodon / lodoff"
    )

    Fields = ini_fields_class([])


# ---------------------------------------------------------------------------------------------------------------------
# Cameras.ini, RearView.ini, reflection.ini
# ---------------------------------------------------------------------------------------------------------------------


def _chase_keys(reader: str, arm: float, height: float, pitch: float, fov: float, rotation: float, acc: bool = True):
    keys = [
        _k(
            'ArmLength',
            IniFloat(default=arm, unit='m'),
            f'Camera arm length, m. {reader} -> follow-car position +0x68; missing: {arm}. The camera follows '
            "sqrt(ArmLength^2 - ArmHeight^2) behind the car body's position (body +0x2a8), lagging by the yaw / pitch "
            'springs, and ArmHeight above it (0x40944e, 0x409c23): ArmLength must not be below ArmHeight (square root '
            'of a negative).',
        ),
        _k('ArmHeight', IniFloat(default=height, unit='m'), f'Height above the car, m; missing: {height}.'),
        _k(
            'YawBackTension',
            IniFloat(default=0.2),
            f"Damping of the camera's yaw lag (angle between the car's heading and the camera, turns). {reader} -> "
            'follow-car position +0x70; missing: 0.2. Per update (0x40998c): lag velocity += (-k x lag - '
            'YawBackTension x sqrt(k) x velocity) / 60, k = YawOutTension; the damping doubles while the lag grows. '
            'Higher: slower, less overshoot.',
        ),
        _k(
            'YawOutTension',
            IniFloat(default=0.5),
            f'Spring pulling the camera back behind the car (yaw lag, turns). {reader} -> follow-car position +0x6c; '
            'missing: 0.5. k = YawOutTension, x 16 x |lag| above 1/16 turn (0x40995f); 0: no pull, the yaw filter is '
            'skipped (0x40993c). Higher: the camera stays closer behind the car.',
        ),
        _k(
            'PitchBackTension',
            IniFloat(default=0.25),
            "Damping of the camera's pitch lag (turns), as YawBackTension for the yaw: velocity += (-k x lag - "
            f'PitchBackTension x sqrt(k) x velocity) / 60 (0x409b11). {reader} -> follow-car position +0x78; missing: '
            '0.25.',
        ),
        _k(
            'PitchOutTension',
            IniFloat(default=1.5),
            "Spring pulling the camera's pitch lag back to 0, as YawOutTension: k = PitchOutTension, x 24 x |lag| "
            'above 1/24 turn, x speed / 26.8218 above 26.8218 m/s (the forward speed car +0xc60, 0x409ad2); 0: no '
            f'pitch filter. {reader} -> follow-car position +0x74; missing: 1.5.',
        ),
        _k(
            'Pitch',
            IniFloat(default=pitch),
            'View tilt, turns (1 = 360 degrees), positive down: the look-at-follow-car behaviour (+0x8) turns its view '
            f'about its x axis by it (0x4081f0 -> 0x5ff590). {reader}; missing: {pitch} (0.026 = 9.4 degrees down; the '
            'shipped 0.9667 = 12 degrees up).',
        ),
    ]
    if acc:
        keys += [
            _k(
                'AccSpring',
                IniFloat(default=3.0),
                'Stiffness of the camera distance spring while the camera is pushed back (displacement <= 0, e.g. '
                f'accelerating). {reader} -> follow-car position +0x7c; missing: 3. With AccelerationEnhancement (high '
                'and low views, 0x409559): velocity += (force - spring x displacement - damper x sqrt(spring) x '
                'velocity) / 60, force = -0.5 x car +0xc54 (the acceleration, 0x426a24), -1.5 x it when braking (car '
                '+0x648 / byte +0x631, 0x4095a6); displacement clamped to -3..1 m and added to the arm (negative = '
                'farther, 0x4097b7); below a forward speed (car +0xc60) of 2.23515 m/s it decays x 0.95 per update.',
            ),
            _k('AccDamper', IniFloat(default=2.0), 'Its damping; missing: 2.'),
            _k(
                'DeAccSpring',
                IniFloat(default=20.0),
                'Stiffness of the distance spring while the camera is pulled in (displacement > 0, e.g. braking). '
                f'{reader} -> follow-car position +0x84; missing: 20. As AccSpring.',
            ),
            _k('DeAccDamper', IniFloat(default=12.0), 'Its damping; missing: 12.'),
        ]
    keys += [
        _k('FOV', IniFloat(default=fov, unit='deg'), f'Field of view, degrees; missing: {fov}.'),
        _k(
            'RotationTension',
            IniFloat(default=rotation),
            f'{reader} -> up-vector behaviour +0x18; missing: {rotation}. No effect found: its only reader (0x40b296) '
            'decays the roll state (roll -= roll x RotationTension), whose input car +0xc80 x car +0xc60 is multiplied '
            "by the constant 0.0 (0x65d738): the roll stays 0, the camera's up vector (0, 1, 0).",
        ),
    ]
    return keys


def _bumper_keys():
    return [
        _k(
            'FOV',
            IniFloat(default=90.0, unit='deg'),
            'Field of view, degrees (Cameras_ReadBumper 0x410520 -> bumper controller +0x24); missing: 90. The bumper '
            'view has no FOV behaviour: SpeedEnhancement does not change it.',
        ),
        _k('ArmHeight', IniFloat(default=0.38, unit='m'), 'Camera height, m; missing: 0.38.'),
        _k(
            'Pitch',
            IniFloat(default=0.418),
            'Cameras_ReadBumper 0x410520 -> look-at-mount behaviour +0x14; missing: 0.418. No effect found: its only '
            "reader 0x408830 rotates a local matrix by it and never reads it; the bumper view looks along the car's z "
            "axis, up = the car's up.",
        ),
    ]


_CAMERA_VIEWS = [
    ('high', 'Cameras_ReadHigh 0x40f360', 6.3, 1.5, 0.026, 71.5, 4.0, True),
    ('low', 'Cameras_ReadLow 0x40e970', 5.1, 1.5, 0.026, 71.5, 4.0, True),
    ('bird', 'Cameras_ReadBird 0x40fd50', 17.0, 3.75, 1.009, 55.0, 4.0, False),
]


# each reader keeps its values three times (0x40a2a0...); a camera picks the set by the game rules kNumPlayers and
# kOptionsSplitScreenType (0x40f1e0...)
_CAMERA_SETS = (
    ('', 'one player'),
    ('-2plr', 'split screen (kOptionsSplitScreenType 0, HUD <HUD2PV>; most likely side by side)'),
    ('-2ptb', 'split screen (kOptionsSplitScreenType non-zero, HUD <HUD2PH>; most likely top / bottom)'),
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
                    'Jump camera (Cameras_ReadMaster 0x40e730 -> director +0xa8): 0 never; 1 shot 1 at every jump; '
                    'other values (2 when missing) shots 1, 2, 3 in turn (0x40e090; one counter 0x6d1e44 for every '
                    'player). Shown only while the game option kOptionsJumpCam (rule 0x29) is on (0x40ddb7).',
                ),
                _k(
                    'AccelerationEnhancement',
                    IniInt(default=1),
                    "Non-zero: the chase cameras' distance follows the acceleration (behaviour +0x61).",
                ),
                _k(
                    'SpeedEnhancement',
                    IniInt(default=1),
                    'Non-zero: the field of view follows the speed (Cameras_ReadMaster 0x40e730 -> byte +0x20 of the '
                    "low, high and bird views' FOV behaviours): 0x407c30 aims at FOV + 1.4 x (the forward speed car "
                    "+0xc60 - 22.3515) above 22.3515 m/s (50 mph), at most 170, and moves the view's FOV 5 % of the "
                    'way per update. Shipped: 0.',
                ),
                _k(
                    'LookBackTarget',
                    IniInt(default=1),
                    'Cameras_ReadMaster 0x40e730 -> camera director +0xa7 (1 when non-zero); missing: 1. No reader '
                    'found (the only instructions addressing +0xa7 write it: 0x40cbd6, 0x40e8d6, 0x40e8f0).',
                ),
            ],
            'Camera options',
        )
    ]
    for view, reader, arm, height, pitch, fov, rotation, acc in _CAMERA_VIEWS:
        for suffix, who in _CAMERA_SETS:
            name = view + suffix
            sections.append(
                _section(
                    name.replace('-', '_'),
                    name,
                    _chase_keys(reader, arm, height, pitch, fov, rotation, acc),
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
                    'Jump camera trigger (Cameras_ReadJump 0x410f50 -> director +0xb8); missing: 16. A shot starts '
                    "(0x40dd30) only while the player car body's 16-bit counter +0x254 (the physics steps without "
                    'wheel contact, 0x4d3ec0) is above it, with kOptionsJumpCam on, the low / high / bird / bumper '
                    'view active, the forward speed (car +0xc60) at least 22.3515 m/s and body +0x70 >= 0.7071.',
                ),
                _k('JumpMinimumHold', IniFloat(default=0.75, unit='s'), 'Shortest time it shows; missing: 0.75.'),
                _k('JumpMaximumHold', IniFloat(default=2.75, unit='s'), 'Longest time; missing: 2.75.'),
            ]
            + [
                item
                for i in (1, 2, 3)
                for item in (
                    _k(
                        f'JumpClockSpeed{i}',
                        IniFloat(default=0.5),
                        f'Game clock rate during jump shot {i} (director +0x{0xB4 + 0x10 * i:x}: the clock rate '
                        "0x7221f4 = max(value, 0) from the shot's start, the old rate restored at its end, 0x40e433); "
                        "missing: 0.5. The shot's hold timer runs at 1 / value (0x40e359).",
                    ),
                    _k(
                        f'JumpFOV{i}',
                        IniFloat(default=45.0, unit='deg'),
                        f'Field of view of shot {i}, degrees (director +0x{0xB8 + 0x10 * i:x}, set when the shot '
                        'starts, 0x40e212); missing: 45. Beyond 1 m from the car the view uses FOV x (1 - 0.5 / '
                        'distance) (0x40e335).',
                    ),
                    _k(
                        f'JumpAmountLeadCar{i}',
                        IniFloat(default=5.0),
                        f'Cameras_ReadJump 0x410f50 -> director +0x{0xC0 + 0x10 * i:x}, copied to +0x100 when shot {i} '
                        "starts; missing: 5. No reader of +0x100 found; the jump camera looks at the car body's "
                        'position (0x40e24a).',
                    ),
                    _k(
                        f'JumpCameraHeight{i}',
                        IniFloat(default=3.0),
                        f"Minimum camera height of shot {i} above the car body's position, m (director "
                        f"+0x{0xBC + 0x10 * i:x}); missing: 3. The shot's camera stands at a point from 0x4be990 (not "
                        'traced), its height max(point height + 2, body height + JumpCameraHeight) (0x40e1b2).',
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
                    'Orbit step of the matrix (360) camera, turns per update (Cameras_ReadMatrix 0x410ce0 -> matrix '
                    'position +0xc); missing: 0.1. The angle starts at -0.25 turn; at 0.75 (one turn) the camera '
                    'returns to the previous view (0x40a6d0, 0x40e560).',
                ),
                _k('MatrixFOV', IniFloat(default=60.0, unit='deg'), 'Its field of view; missing: 60.'),
                _k(
                    'MatrixArmVectorX',
                    IniFloat(default=4.5, unit='m'),
                    "Orbit radius along the car's x axis, m (matrix position +0x14); missing: 4.5: x = (X + d) x "
                    'cos(angle) (0x40a719; d = +0x10, not traced).',
                ),
                _k(
                    'MatrixArmVectorY',
                    IniFloat(default=0.0, unit='m'),
                    "Camera height above the car body's position, m (+0x18); missing: 0: y = Y + sin(angle / 2), -0.71 "
                    'at the start, +0.71 at the end.',
                ),
                _k(
                    'MatrixArmVectorZ',
                    IniFloat(default=7.88, unit='m'),
                    "Orbit radius along the car's z axis, m (+0x1c); missing: 7.88: z = (Z + d) x sin(angle), so the "
                    'orbit starts behind the car.',
                ),
            ],
            'Matrix (360) camera: one orbit of the car, armed with the game option kOptions360Cam (0x40e470)',
        )
    )
    return sections


class Nfs6CamerasIni(IniFile):
    block_description = (
        'NFS Hot Pursuit 2 PC `Cars/Cameras.ini`: the race cameras (the same for every car), '
        'read when the file exists by Cameras_ReadMaster 0x40e730 and one reader per view; `-2plr` / `-2ptb` are '
        "the split screen views. Missing keys keep the readers' defaults"
    )

    Fields = ini_fields_class(_camera_sections())


_NO_REARVIEW = 'the file is never opened: no RearView.ini name in the executable'


class Nfs6RearViewIni(IniFile):
    block_description = (
        'NFS Hot Pursuit 2 PC `Cars/RearView.ini`. Not read: no RearView.ini name in the executable (no string, no '
        'format building it). The rear view mirror is the HUD widget HudRearView (0x477d20), shown by the option '
        'kOptionsHUDRearViewMirror; where its view settings come from: not traced'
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
        'NFS Hot Pursuit 2 PC `Cars/reflection.ini`: the environment map brightness, read by Reflection_Init '
        '0x53dfc0 when the display caps allow it ([0x722c18] +0x2f8 bit 0 clear), which also sets up the environment '
        "map (six 128 x 128 cube faces and a 128 x 128 map); most likely the cars' dynamic reflections (not traced). "
        'No existence check: without the file each channel stays 255'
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
                        f'Environment map brightness, {c} 0..255 -> reflection +{o}; missing: 255. Its low byte is a '
                        'colour channel of the quads 0x53f7e0 builds (0x53f9a3).',
                    )
                    for c, o in (('red', '0x8'), ('green', '0xc'), ('blue', '0x10'))
                ],
                'Reflection brightness',
            ),
            _section(
                'render',
                'render',
                [
                    _not_read('cubeface_dimension', IniInt(), 'no such string; both maps are 128 x 128'),
                    _not_read('enviromap_dimension', IniInt(), 'no such string; both maps are 128 x 128'),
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
        'NFS Hot Pursuit 2 PC engine sound table ("CRDl"), an item of `audio/sfx/cartable.viv` (EngineAudio_Load '
        '0x4355e0 reads `cartable.viv` of the AUDIO/SFX folder, 0x4358b1; the identical `Cars/cartable.viv` is not '
        'read). The loader takes `engine.ltb`, `engine.ctb` and `engine.rpm` (`engine.htb` / `engine.btb` are never '
        'loaded) and EngineAudio_RelocateTables 0x4354c0 turns the offsets into pointers (flag +5). EngineAudio_Update '
        '0x4349e0 plays up to 16 voices, the 8 slots of engine.ctb and the 8 of engine.ltb (most likely coast / '
        "load), crossfaded by the car's byte +0x628 smoothed (most likely the throttle): ltb voices x 0x6938f0[v], ctb "
        'voices x 0x6938f0[127 - v]. Each voice reads its volume table at entry 32 + sound index x 408 / 128 '
        '(0x51d224: 32 at MinRPM .. 436 at RedLine; sound index = (rpm - MinRPM) x 127 / (RedLine - MinRPM), 0..127, '
        "0x435430); its pitch, cents = (trunc(entry x 127 / 440) - 64) x the car's audio value +0x1c / 64 + the "
        "patch's base + +0x20 (0x434a94): the pitch tables are not read. engine.rpm's data is never read, but without "
        'it the sound index is 0 at every rpm (0x435472)'
    )
    serializer = 'CompleteJsonSerializer'

    class Fields(DeclarativeCompoundBlock.Fields):
        magic = (UTF8Block(length=4, value_validator=Eq('CRDl')), {'description': 'Magic "CRDl"'})
        version = (IntegerBlock(length=1), {'description': '2 in every file'})
        relocated = (
            IntegerBlock(length=1),
            {'description': 'Set to 1 by the game once the offsets are pointers (0x4354c0); 0 in the files'},
        )
        unk0 = (IntegerBlock(length=1), {'description': '0 in every file', 'is_unknown': True})
        unk1 = (IntegerBlock(length=1), {'description': '0 (engine.rpm) or 100', 'is_unknown': True})
        header_values = (
            ArrayBlock(child=IntegerBlock(length=2), length=12),
            {
                'description': 'Header values, the same in every file (20, 15, 500, 0, 200, 0, 100, 40, 300, 0, 100, '
                '0: 16-bit words); no reader found',
                'is_unknown': True,
            },
        )
        slots = (
            ArrayBlock(child=IntegerBlock(length=1, is_signed=True), length=8),
            {
                'description': "Engine sample of each slot: index in the car's patch table (0 lelo, 1 lemd, 2 lehi, "
                "3 lxlo, 4 lxmd, 5 lxhi, 6 ceid, 7 cemd, 8 cehi, 9 cxid, 10 cxmd, 11 cxhi: <name>.bnk of the car's "
                "engine viv, 0x435260), -1 = slot unused (skipped). The voice count (0x435570) is 16 when engine.ltb's "
                "slot 1 is used, else 8 when engine.ctb's slot 0 is, else 0 (it tests slot byte i / 8, not i)"
            },
        )
        reserved = (
            ArrayBlock(child=IntegerBlock(length=1), length=0x100),
            {'description': 'Zeros in every file', 'is_unknown': True},
        )
        volume_table_offsets = (
            ArrayBlock(child=IntegerBlock(length=4), length=8),
            {
                'description': 'Per slot: offset of its volume table from this entry (pointer = entry address + '
                'value), 0 for an unused slot'
            },
        )
        pitch_table_offsets = (
            ArrayBlock(child=IntegerBlock(length=4), length=8),
            {
                'description': 'Per slot: offset of its pitch table from this entry, 0 for an unused slot; relocated '
                '(0x4354c0) but never read: EngineAudio_Update computes the pitch from the volume-table entry'
            },
        )
        tables = (
            ArrayBlock(
                child=ArrayBlock(child=IntegerBlock(length=1, is_signed=True), length=CRDL_TABLE_SIZE),
                byte_length=(REMAINING, 'file size - 0x168'),
            ),
            {
                'description': 'The tables, 512 signed bytes each. Volume tables: the game reads entry 32 + sound '
                'index x 408 / 128 for sound index 0..127 (32 at MinRPM .. 436 at RedLine, every third or fourth '
                "entry; 0x51d224, 0x434a8a); volume = entry x the voice's level / 128 x the crossfade weight / 128 "
                '(127 = full). Pitch tables: not read'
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
