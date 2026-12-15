import unittest

from container.latest_sequence import newest_tag, published_tags


class LatestSequenceTest(unittest.TestCase):
    def test_older_job_cannot_promote_its_own_version_over_a_newer_tag(self):
        self.assertEqual(newest_tag(["02", "09", "100", "latest", "0.1", "sha-abc"], "08"), "100")

    def test_works_before_the_index_lists_the_tag_just_published(self):
        self.assertEqual(newest_tag(["latest", "07"], "08"), "08")

    def test_follows_registry_pagination_and_rejects_another_host(self):
        start = "https://ghcr.io/v2/owner/app/tags/list?n=100"
        second = "https://ghcr.io/v2/owner/app/tags/list?n=100&last=02"
        pages = {
            start: ({"tags": ["01", "02"]}, '</v2/owner/app/tags/list?n=100&last=02>; rel="next"'),
            second: ({"tags": ["03"]}, ""),
        }
        self.assertEqual(list(published_tags("owner/app", pages.__getitem__)), ["01", "02", "03"])
        pages[start] = ({"tags": ["01"]}, '<https://elsewhere.invalid/tags/list>; rel="next"')
        with self.assertRaisesRegex(ValueError, "paginação"):
            list(published_tags("owner/app", pages.__getitem__))
