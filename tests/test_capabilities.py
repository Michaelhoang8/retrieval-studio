import json
import csv
import io
from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path
from portfolio import capabilities as c, ml_apps as ml
from portfolio.db import initialize, connect, SCHEMA
from portfolio.validation import ValidationError, NotFoundError

def enhanced(path, data, function):
    return c.enrich(path, data, function(data))

class AnalysisCapabilities(unittest.TestCase):

    def test_bm25_prefers_concise_document_and_limits_results(self):
        data = {'documents': 'needle\n---\nneedle ' + 'hay ' * 100 + '\n---\nother terms', 'query': 'needle', 'algorithm': 'bm25', 'top_k': 1}
        result = ml.search(data)
        self.assertEqual(result['results'][0]['document'], 1)
        self.assertEqual(len(result['results']), 1)
        self.assertGreater(result['results'][0]['bm25_score'], 0)
        with self.assertRaises(ValidationError):
            ml.search({**data, 'top_k': 0})
        with self.assertRaises(ValidationError):
            ml.search({**data, 'algorithm': 'unknown'})
if __name__ == '__main__':
    unittest.main()
