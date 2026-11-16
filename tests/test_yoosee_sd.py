import struct
import unittest
from unittest.mock import Mock

from test_core import ROOT
from yoosee_sd import DAY_MS, list_page, parse_page


def page(count=2, types=1, package=0xffffffff, index=0):
    header = struct.pack('<BIIIIQB',2,package,index,2,count,1_700_000_000_000,types)
    names = (b'allday' + bytes(11)) * types
    return header + names + b''.join(struct.pack('<IIB',i*66000,65979,0) for i in range(count))


class SdTests(unittest.TestCase):
    def test_units_and_page_boundaries(self):
        result = parse_page(page())
        self.assertEqual(result['pages'],2)
        self.assertEqual(result['entries'][1],{'start_ms':1_700_000_066_000,
            'end_ms':1_700_000_131_979,'duration_ms':65979,'type':'allday'})
        dates = parse_page(page(types=0), dates=True)
        self.assertEqual(dates['entries'][0],{'start_ms':1_700_000_000_000})

    def test_rejects_truncated_multipart_oversized_or_bad_type(self):
        for payload in (b'',page()[:-1],page(package=0),page(count=51),page(types=0),page(index=3)):
            with self.subTest(length=len(payload)), self.assertRaises(ValueError):parse_page(payload)

    def test_bounded_query_wire_and_matching_page(self):
        client = Mock()
        list_page(client,0,DAY_MS-1,page=1)
        domain,command,payload,accept = client.exchange.call_args.args
        self.assertEqual((domain,command),(0,16))
        self.assertEqual(struct.unpack_from('<BQQII',payload),(2,0,DAY_MS-1,50,1))
        self.assertEqual(len(payload),43)
        self.assertIsNone(accept(18,page(index=1)))
        self.assertIsNone(accept(16,page(index=0)))
        self.assertEqual(accept(16,page(index=1))['count'],2)
        with self.assertRaises(ValueError):accept(255,b'')
        for args in ((0,DAY_MS,0,False),(0,32*DAY_MS,0,True),(0,1,True,False),(-1,0,0,False)):
            with self.assertRaises(ValueError):list_page(client,*args)


if __name__ == '__main__':unittest.main()
