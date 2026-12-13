"""NFS5 Porsche Unleashed INI files, read with Porsche.exe's reader (`parse_porsche_ini`): a car's texture pages and
body styles `GameData/CarModel/<car>.tpg` (a front-end model's `FEData/Models/<model>.tpg` too) and the stripe packages
`GameData/CarModel/packages.ini`. Readers in nfs-web `decomp/nfs5/Porsche.exe.gzf` (notes:
`port-work/car-render/paint-textures.md`); the keys Porsche.exe has no string of are not read by it."""

from typing import Dict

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
    parse_porsche_ini,
)


def _key(name, block, text):
    return (name, block, {'description': text})


def _slot_keys(entries: int, reader: str) -> list:
    """`count` entries `geometry<i>` (a geometry slot) or `texture<i>` (texture slot 60 + it) with `type<i>` (the
    slot's value), i = 1..count, as `reader` reads them"""
    return [
        _key('count', IniInt(default=0), f'Number of entries (i = 1..count), {reader}'),
        _key(
            'geometry',
            IniArray(IniInt(), entries, 'geometry%d', first_index=1),
            'Entry i: a geometry slot (0..59); missing: the texture slot `texture<i>`',
        ),
        _key(
            'texture',
            IniArray(IniInt(), entries, 'texture%d', first_index=1),
            'Entry i without `geometry<i>`: the slot 60 + this (a texture slot); missing: 0',
        ),
        _key('type', IniArray(IniInt(), entries, 'type%d', first_index=1), "Entry i: the slot's value; missing: 0"),
    ]


_VECTOR = '`x,y,z` (read with `sscanf("%f,%f,%f")`, 0x523b50)'


class Nfs5TexturePages(IniFile):
    """`GameData/CarModel/<car>.tpg`: the texture pages of a car and its body styles (Porsche.exe `Tpg_Open` 0x437850)"""

    ini_parser = staticmethod(parse_porsche_ini)

    @property
    def schema(self) -> Dict:
        return {
            **super().schema,
            'block_description': 'NFS5 car texture pages and body styles (`GameData/CarModel/<car>.tpg`, a front-end '
            "model's `FEData/Models/<model>.tpg`; Porsche.exe Tpg_Open 0x437850): the texture pages the race builds "
            'from the images of the files (R3DObject_BuildTexturePages 0x442790), which image each page gets '
            '(R3DCar_IsImageUsed 0x439c60), the body styles (R3DCar_SetBodyStyle 0x437b00) and the bounds of the '
            'moving parts (CarModel_LoadBoundingPoints 0x441a10). Key and section names are case-sensitive; '
            "TailsLab's car export reads them (`nfs5Car`: styles, header, pages, page layers)",
        }

    Fields = ini_fields_class(
        [
            (
                'header',
                IniSection(
                    'header',
                    [
                        _key(
                            'numfiles',
                            IniInt(default=0),
                            "Number of the files `[file<N>.details]`, N = 1..numfiles: file N is the CRP's FSH part "
                            'N - 1, or a global file (0x442790)',
                        ),
                        _key('numtpages', IniInt(default=0), 'Number of the texture pages `[tpage<N>.details]`'),
                        _key(
                            'file_names',
                            IniArray(IniString(), 16, 'file%d', first_index=1),
                            'The name of file N (`exterior.fsh`...): not read by Porsche.exe',
                        ),
                        _key('numstyles', IniInt(), 'Number of the body styles: not read by Porsche.exe'),
                        _key(
                            'drivercampos',
                            IniString(default='-0.36,0.4,-0.25'),
                            f'The in-car camera position, CRP axes, {_VECTOR}; missing: -0.36,0.4,-0.25',
                        ),
                        _key(
                            'drivercamrot',
                            IniString(default='0,0,0'),
                            f'The in-car camera rotation, {_VECTOR}; missing: 0,0,0',
                        ),
                        _key(
                            'drivercamposstyle',
                            IniArray(IniString(), 16, 'drivercamposstyle%d'),
                            'The in-car camera position of body style N (0-based); missing: `drivercampos`',
                        ),
                        _key(
                            'drivercamrotstyle',
                            IniArray(IniString(), 16, 'drivercamrotstyle%d'),
                            'The in-car camera rotation of body style N (0-based); missing: `drivercamrot`',
                        ),
                        _key(
                            'dooraxis',
                            IniString(default='0,1,0'),
                            f'The axis the doors turn about (pivots 6 and 7), {_VECTOR}; missing: 0,1,0',
                        ),
                        _key('noroof', IniInt(default=0), 'Not 0: the car has no roof'),
                        _key('hoodextent', IniFloat(default=0.15), 'How far the hood opens (pivot 8); missing: 0.15'),
                        _key(
                            'trunkextent', IniFloat(default=-0.15), 'How far the trunk opens (pivot 9); missing: -0.15'
                        ),
                        _key(
                            'headlightextent',
                            IniFloat(default=0.0),
                            'How far the pop-up headlights turn (pivot 0x11); missing: 0',
                        ),
                        _key(
                            'movespoilerextent',
                            IniFloat(default=0.0),
                            'How far the moving spoiler rises (pivot 0x10); missing: 0',
                        ),
                    ],
                    'Section `[header]`: the files and pages, the in-car camera, the bounds of the moving parts',
                ),
                {'description': 'The files and pages, the in-car camera, the bounds of the moving parts'},
            ),
            (
                'damage_zones',
                IniSection(
                    'damagezones',
                    [
                        _key(name, IniFloat(), f'`{name}`')
                        for name in (
                            'width',
                            'length',
                            'frontwidth',
                            'frontlength',
                            'frontcornerlength',
                            'rearcornerlength',
                            'bottom',
                            'height',
                        )
                    ],
                    'Section `[damagezones]`: not read by Porsche.exe (the damage zones are the CRP `zd` parts)',
                ),
                {'description': "The damage zones' box: not read by Porsche.exe"},
            ),
            (
                'pages',
                IniSectionGroup(
                    IniGroupSection(
                        [
                            _key('width', IniInt(), 'Width of the page in texels'),
                            _key('height', IniInt(), 'Height of the page in texels'),
                            _key(
                                'bpp',
                                IniInt(default=1555),
                                'Texel format, decimal: 32 = ARGB8888, 1555 = ARGB1555, 4444 = ARGB4444; missing: 1555',
                            ),
                            _key('persistent', IniInt(), 'Read, not used'),
                            _key(
                                'sourcetpage',
                                IniInt(),
                                'The page (1-based) whose file this page is drawn from; missing: this page',
                            ),
                            _key(
                                'damage',
                                IniInt(default=1),
                                'Not 0: the page keeps a copy without damage for the damage overlays; missing: 1',
                            ),
                            _key('global', IniInt(default=0), 'Read; no car has one'),
                            _key('tile', IniInt(default=0), 'Read before the page is made (wrapping?); no car has one'),
                        ],
                        'Section name, `tpage<N>.details` (N = 1..numtpages)',
                    ),
                    r'tpage\d+\.details',
                    lambda i: f'tpage{i + 1}.details',
                    'The texture pages [tpage1.details]..',
                ),
                {'description': 'The texture pages `[tpage<N>.details]` (R3DObject_BuildTexturePages 0x442790)'},
            ),
            (
                'files',
                IniSectionGroup(
                    IniGroupSection(
                        [
                            _key('tpage', IniInt(), "The page (1-based) the file's images are drawn on"),
                            _key(
                                'global',
                                IniInt(default=0),
                                'k > 0: the images of the global file k - 1 of the CarModel folder (shadow.fsh, '
                                "intglass.fsh, suit.fsh, head.fsh, cabrio.fsh), else of the CRP's FSH part N - 1",
                            ),
                            _key('mirror', IniInt(default=0), 'Not 0: every image is drawn a second time, mirrored'),
                            _key('mirroroffsetx', IniInt(default=0), 'The x offset of the mirrored copies'),
                            _key('mirroroffsety', IniInt(default=0), 'The y offset of the mirrored copies'),
                            _key('offsetx', IniInt(), 'Offset of the images on the page'),
                            _key('offsety', IniInt(), 'Offset of the images on the page'),
                            _key('width', IniInt(), 'Width'),
                            _key('height', IniInt(), 'Height'),
                        ],
                        'Section name, `file<N>.details` (N = 1..numfiles)',
                    ),
                    r'file\d+\.details',
                    lambda i: f'file{i + 1}.details',
                    'The files [file1.details]..',
                ),
                {'description': 'The files of images `[file<N>.details]` (R3DCar_DrawFileImages 0x443f60)'},
            ),
            (
                'styles',
                IniSectionGroup(
                    IniGroupSection(
                        [
                            _key('name', IniString(), 'The name of the body style'),
                            *_slot_keys(32, 'the geometry configuration of the style (R3DCar_SetBodyStyle 0x437b00)'),
                            _key('stripe', IniInt(default=0), 'Not 0: the style takes stripe packages'),
                        ],
                        'Section name, `style<N>` (body style N - 1)',
                    ),
                    r'style\d+',
                    lambda i: f'style{i + 1}',
                    'The body styles [style1]..',
                ),
                {'description': 'The body styles `[style<N>]`: the slot values a car of the style has'},
            ),
            (
                'image_rules',
                IniSectionGroup(
                    IniGroupSection(
                        [
                            *_slot_keys(8, 'each a slot the car must have that value in (R3DCar_IsImageUsed 0x439c60)'),
                            _key('frontend', IniInt(default=-1), '0 / 1: drawn only outside / in the front end'),
                            _key('night', IniInt(default=-1), '0 / 1: drawn only on a day / night track'),
                            _key('testdrive', IniInt(default=-1), '0 / 1: drawn only outside / in a test drive'),
                        ],
                        'Section name, `file<N>.<image>`: the image of file N (4-char alias without trailing spaces)',
                    ),
                    # a file's details section is not an image's
                    r'file\d+\.(?!details$).+',
                    None,
                    'The rules of the images [file<N>.<image>]',
                ),
                {
                    'description': 'When an image of a file is drawn on its page `[file<N>.<image>]`; an image '
                    'without a section is always drawn (R3DCar_IsImageUsed 0x439c60)'
                },
            ),
        ]
    )


class Nfs5StripePackages(IniFile):
    """`GameData/CarModel/packages.ini`: the stripe packages of every car (Porsche.exe 0x443760)"""

    ini_parser = staticmethod(parse_porsche_ini)

    @property
    def schema(self) -> Dict:
        return {
            **super().schema,
            'block_description': 'NFS5 stripe packages (`GameData/CarModel/packages.ini`, read by Porsche.exe '
            "0x443760, applied by 0x443db0 to the paint bands of a car's texture pages): per package, the colour of "
            'each paint band. Shared by every car: a car record picks its package (`_STRIPEPACKAGE`, 0-based)',
        }

    Fields = ini_fields_class(
        [
            (
                'header',
                IniSection(
                    'header',
                    [_key('count', IniInt(default=1), 'Number of the packages `[package<N>]`; missing: 1')],
                    'Section `[header]`',
                ),
                {'description': 'The number of packages'},
            ),
            (
                'packages',
                IniSectionGroup(
                    IniGroupSection(
                        [
                            _key(
                                'band',
                                IniArray(IniInt(), 18, 'band%d'),
                                'The colour of paint band k (`_COLORCONFIG` index: 0 the body, 1 and 2 the accents, 3 '
                                'the interior); missing: 0, bands 14 and 15 3',
                            )
                        ],
                        'Section name, `package<N>` (package N - 1)',
                    ),
                    r'package\d+',
                    lambda i: f'package{i + 1}',
                    'The packages [package1]..',
                ),
                {'description': 'The packages `[package<N>]`, N = 1..count'},
            ),
        ]
    )


# every section and section group block under a class name of its own (`Nfs5TexturePagesStyles`...): the docs list
# each one's keys, the GUI's block_class_mro starts with it
NFS5_INI_SECTIONS = []
for _file_class in (Nfs5TexturePages, Nfs5StripePackages):
    for _name, _field_block in _file_class().field_blocks:
        _block = _field_block.child if isinstance(_field_block, IniSectionGroup) else _field_block
        if isinstance(_block, IniSection) and _block.__class__ in (IniSection, IniGroupSection):
            _camel = ''.join(p[:1].upper() + p[1:] for p in _name.split('_'))
            _block.__class__ = type(f'{_file_class.__name__}{_camel}', (_block.__class__,), {})
            NFS5_INI_SECTIONS.append(_block)
