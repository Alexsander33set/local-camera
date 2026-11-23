import struct
import unittest
from unittest.mock import Mock, patch

from test_core import ROOT
from yoosee_sd import DAY_MS, list_calendar, list_page, list_timeline, parse_page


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

    def test_timeline_includes_midnight_overlap_and_all_pages_without_duplicate_records(self):
        client = Mock()
        def entry(start,end):
            return {'start_ms':start,'end_ms':end,'duration_ms':end-start,'type':'allday'}
        previous, first, second, extra = (entry(DAY_MS-20,DAY_MS+10), entry(DAY_MS+15,DAY_MS+20),
                                          entry(DAY_MS+25,DAY_MS+35), entry(2*DAY_MS+10,2*DAY_MS+20))
        with patch('yoosee_sd.list_page', side_effect=[
            {'pages':1,'entries':[previous,entry(DAY_MS-40,DAY_MS-30)]},
            {'pages':2,'entries':[first]}, {'pages':2,'entries':[second,first]},
            {'pages':1,'entries':[extra]}
        ]) as pages:
            result = list_timeline(client, DAY_MS, 2*DAY_MS+100)
        self.assertEqual(result['entries'], [previous, first, second, extra])
        self.assertEqual([call.args[1:] for call in pages.call_args_list],
                         [(0, DAY_MS-1), (DAY_MS, 2*DAY_MS-1), (DAY_MS, 2*DAY_MS-1, 1),
                          (2*DAY_MS, 2*DAY_MS+100)])

    def test_calendar_marks_local_recorded_days_including_midnight_overlap(self):
        first = DAY_MS + 3 * 3_600_000
        second, third, end = (first + i * DAY_MS for i in range(1, 4))
        with patch('yoosee_sd.list_page', side_effect=[
            {'entries': []},
            {'entries': [{'start_ms': second - 2000, 'end_ms': second + 2000}]},
            {'entries': []}, {'entries': []}
        ]) as pages:
            result = list_calendar(Mock(), [first, second, third, end])
        self.assertEqual(result['entries'], [{'start_ms': first}, {'start_ms': second}])
        self.assertEqual(pages.call_args_list[-1].args[1:], (third, end - 1))


if __name__ == '__main__':unittest.main()
