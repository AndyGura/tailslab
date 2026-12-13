import unittest
from copy import deepcopy

from library import require_file
from library.exceptions import DataIntegrityException
from resources.eac.nfs5_ini import Nfs5StripePackages, Nfs5TexturePages


class TestNfs5Ini(unittest.TestCase):
    def test_sample_files_write_back_the_same(self):
        for path, block_class in (
            ('test/samples/nfs5/356b.tpg', Nfs5TexturePages),
            ('test/samples/nfs5/packages.ini', Nfs5StripePackages),
        ):
            _, block, data = require_file(path)
            self.assertIsInstance(block, block_class)
            with open(path, 'rb') as f:
                self.assertEqual(block.pack(data), f.read())

    def test_sample_values(self):
        _, _, tpg = require_file('test/samples/nfs5/356b.tpg')
        self.assertEqual(tpg['header']['numtpages'], 11)
        self.assertEqual(tpg['header']['drivercampos'], '-0.281251,0.367433,-0.297547')
        self.assertEqual(tpg['header']['drivercamposstyle'][0], '-0.291251,0.412433,-0.222547')
        self.assertEqual(tpg['damage_zones']['width'], 2.145454)
        style1 = next(s for s in tpg['styles'] if s['section'] == 'style1')
        self.assertEqual(style1['name'], 'Cabrio')
        self.assertEqual(style1['count'], 12)
        _, _, packages = require_file('test/samples/nfs5/packages.ini')
        self.assertEqual(packages['header']['count'], 8)
        self.assertEqual(packages['packages'][2]['band'][:8], [None, 1, None, None, None, None, None, 2])

    def test_porsche_exe_reader(self):
        """Names are case-sensitive, the first key of a name wins, `;` ends a value, spaces and tabs around names and
        values are not theirs, a `[` line without `]` ends a section, a section reads 100 keys"""
        block = Nfs5StripePackages()
        keys = ''.join(f'k{i}=0\n' for i in range(100))
        text = (
            '[Header]\ncount=5\n'
            '[header]\n  count = 3 ; three packages\ncount=4\nCount=6\n'
            '[package1]\nband1=1\n[broken\nband2=2\n'
            f'[package2]\n{keys}band3=1\n'
        )
        data = block.unpack_from_bytes(text.encode('latin-1'))
        self.assertEqual(data['header']['count'], 3)
        self.assertEqual([k['key'] for k in data['header']['other_keys']], ['Count'])
        self.assertEqual(data['packages'][0]['band'][1:3], [1, None])
        self.assertEqual(data['packages'][1]['band'][3], None)
        self.assertEqual([s['section'] for s in data['other_sections']], ['Header'])
        # a changed value keeps the comment after it
        data['header']['count'] = 7
        self.assertIn(b'  count = 7 ; three packages\n', block.pack(data))

    def test_an_image_rule_is_written_only_under_a_rule_name(self):
        """A rule added or renamed is written as `[file<N>.<image>]`: a section of another name (an unnamed rule's
        `[section<i>]`) would be no rule Porsche.exe reads, and no rule read back"""
        _, block, tpg = require_file('test/samples/nfs5/356b.tpg')
        rule = block.field_blocks_map['image_rules'].child.new_data()
        rule['section'] = 'file1.ABCD'
        rule['frontend'] = 1
        data = deepcopy(tpg)
        data['image_rules'].append(rule)
        written = block.unpack_from_bytes(block.pack(data))
        self.assertEqual(written['image_rules'][-1]['section'], 'file1.ABCD')
        self.assertEqual(written['image_rules'][-1]['frontend'], 1)
        for name in (None, '', 'ABCD'):
            data = deepcopy(tpg)
            data['image_rules'].append({**rule, 'section': name})
            with self.assertRaises(DataIntegrityException, msg=name):
                block.pack(data)
        data = deepcopy(tpg)
        data['image_rules'][0]['section'] = 'top'
        with self.assertRaises(DataIntegrityException):
            block.pack(data)


class TestIniLookupItems(unittest.TestCase):
    def test_a_key_spelled_again_in_another_case_is_left_out(self):
        from resources.eac.ini import IniLookup, parse_ini

        lookup = IniLookup(parse_ini(b'[a]\nSize=1\nsize=2\nother=3\n'))
        self.assertEqual(lookup.items('a'), [('Size', '1'), ('other', '3')])
