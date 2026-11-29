"""Tests target split leakage and conflicting labels, not agronomic accuracy."""
import copy
import random
import tempfile
import unittest
from pathlib import Path

from prepare import BKTree, assign_splits, load_overrides


def fixtures():
    rng = random.Random(123)
    return [{'image_id': f'{label}-{i}', 'label': label, 'sha256': f'sha-{label}-{i}',
             'pixel_sha256': f'pixel-{label}-{i}', 'phash': f'{rng.getrandbits(64):016x}',
             'capture_group': '', 'dataset_id': 'fixture', 'official_split': ''}
            for label in ['tomato__leaf__healthy', 'tomato__leaf__early_blight'] for i in range(60)]


class PreparationTests(unittest.TestCase):
    def test_exact_duplicate_removed_and_test_group_preserved(self):
        rows = fixtures()
        duplicate = {**rows[0], 'image_id': 'another-source-copy', 'official_split': 'test'}
        rows.append(duplicate)
        final, quarantine, duplicates, _ = assign_splits(rows)
        self.assertEqual(len(duplicates), 1)
        self.assertFalse(quarantine)
        kept = next(r for r in final if r['pixel_sha256'] == duplicate['pixel_sha256'])
        self.assertEqual(kept['split'], 'test')

    def test_conflicting_duplicate_labels_quarantined(self):
        rows = fixtures()
        rows.append({**rows[0], 'image_id': 'bad-label', 'label': 'tomato__leaf__early_blight'})
        _, quarantine, _, _ = assign_splits(rows)
        self.assertEqual({r['image_id'] for r in quarantine}, {rows[0]['image_id'], 'bad-label'})

    def test_near_duplicates_same_split_and_reproducible(self):
        rows = fixtures()
        near = {**rows[0], 'image_id': 'near-copy', 'sha256': 'other-bytes',
                'pixel_sha256': 'other-pixels', 'phash': f'{int(rows[0]["phash"],16) ^ 1:016x}'}
        rows.append(near)
        first = assign_splits(copy.deepcopy(rows))[0]
        second = assign_splits(copy.deepcopy(rows))[0]
        a = {r['image_id']: r['split'] for r in first}
        self.assertEqual(a, {r['image_id']: r['split'] for r in second})
        self.assertEqual(a[rows[0]['image_id']], a['near-copy'])
        for label in {r['label'] for r in first}:
            self.assertEqual({r['split'] for r in first if r['label'] == label}, {'train','validation','test'})

    def test_known_leaf_group_stays_together(self):
        rows = fixtures()
        rows[0]['capture_group'] = rows[1]['capture_group'] = 'same-leaf'
        final = assign_splits(rows)[0]
        partitions = {r['image_id']: r['split'] for r in final}
        self.assertEqual(partitions[rows[0]['image_id']], partitions[rows[1]['image_id']])

    def test_bktree_finds_expected_neighbors(self):
        tree = BKTree()
        for value in [0, 1, 3, 255]:
            tree.add(value, value)
        self.assertEqual({i for _,i in tree.query(0, 1)}, {0,1})


class InheritanceTests(unittest.TestCase):
    def test_earlier_splits_are_kept_and_new_images_are_placed(self):
        rows = fixtures()
        first = {r['image_id']: r['split'] for r in assign_splits(copy.deepcopy(rows))[0]}
        rng = random.Random(7)
        new = [{'image_id': f'new-{i}', 'label': 'tomato__leaf__healthy', 'sha256': f'sha-new-{i}',
                'pixel_sha256': f'pixel-new-{i}', 'phash': f'{rng.getrandbits(64):016x}',
                'capture_group': '', 'dataset_id': 'fixture', 'official_split': ''} for i in range(20)]
        second = {r['image_id']: r['split'] for r in assign_splits(copy.deepcopy(rows + new), inherited=first)[0]}
        for image_id, split in first.items():
            self.assertEqual(second[image_id], split)
        self.assertTrue(all(f'new-{i}' in second for i in range(20)))

    def test_without_the_older_release_the_new_images_change_the_assignment(self):
        rows = fixtures()
        first = {r['image_id']: r['split'] for r in assign_splits(copy.deepcopy(rows))[0]}
        self.assertEqual(set(first.values()), {'train', 'validation', 'test'})

    def test_related_images_with_different_old_splits_go_to_the_safest(self):
        rows = fixtures()
        rows[0]['capture_group'] = rows[1]['capture_group'] = 'same-leaf'
        got = {r['image_id']: r['split'] for r in assign_splits(
            rows, inherited={rows[0]['image_id']: 'train', rows[1]['image_id']: 'test'})[0]}
        self.assertEqual(got[rows[0]['image_id']], 'test')
        self.assertEqual(got[rows[1]['image_id']], 'test')


class FieldSplitTests(unittest.TestCase):
    def rows(self):
        rng = random.Random(7)
        old = fixtures()
        field = [{'image_id': f'field-{label}-{i}', 'label': label, 'sha256': f'fs-{label}-{i}',
                  'pixel_sha256': f'fp-{label}-{i}', 'phash': f'{rng.getrandbits(64):016x}',
                  'capture_group': '', 'dataset_id': 'wild', 'official_split': ''}
                 for label in ['tomato__leaf__healthy', 'tomato__leaf__early_blight'] for i in range(100)]
        return old, field

    def test_field_photos_get_their_own_larger_test_share_and_old_splits_stay(self):
        old, field = self.rows()
        first = {r['image_id']: r['split'] for r in assign_splits(copy.deepcopy(old))[0]}
        final = assign_splits(copy.deepcopy(old + field), inherited=first, field_sources={'wild'},
                              field_targets=(.55, .15, .30))[0]
        got = {r['image_id']: r for r in final}
        self.assertTrue(all(got[i]['split'] == s for i, s in first.items()), 'inherited images must not move')
        wild = [r for r in final if r['dataset_id'] == 'wild']
        share = {part: sum(r['split'] == part for r in wild) / len(wild) for part in ('train', 'validation', 'test')}
        self.assertAlmostEqual(share['test'], .30, delta=.04)
        self.assertAlmostEqual(share['train'], .55, delta=.05)
        for label in ('tomato__leaf__healthy', 'tomato__leaf__early_blight'):
            self.assertAlmostEqual(sum(r['split'] == 'test' for r in wild if r['label'] == label), 30, delta=4)

    def test_without_field_sources_the_original_rules_apply(self):
        old, field = self.rows()
        a = {r['image_id']: r['split'] for r in assign_splits(copy.deepcopy(old + field))[0]}
        b = {r['image_id']: r['split'] for r in assign_splits(copy.deepcopy(old + field), field_sources=())[0]}
        self.assertEqual(a, b)


class OverrideTests(unittest.TestCase):
    def write(self, text):
        path = Path(tempfile.mkdtemp()) / 'o.csv'
        path.write_text(text)
        return path

    def test_missing_file_means_no_overrides(self):
        self.assertEqual(load_overrides(Path('/nonexistent/o.csv')), {})

    def test_valid_rows_load(self):
        got = load_overrides(self.write('relative_path,action,label,reviewer,reason\n'
                                        'a.jpg,exclude,,AB,blurred\nb.jpg,relabel,x__leaf__y,AB,clear spots\n'))
        self.assertEqual(set(got), {'a.jpg', 'b.jpg'})

    def test_every_problem_is_reported(self):
        with self.assertRaises(SystemExit) as caught:
            load_overrides(self.write('relative_path,action,label,reviewer,reason\n'
                                      'a.jpg,delete,,AB,x\nb.jpg,relabel,,AB,x\nc.jpg,exclude,,,\na.jpg,exclude,,AB,x\n'))
        message = str(caught.exception)
        for part in ('action must be', 'relabel needs a label', 'reviewer and reason', 'duplicate entry'):
            self.assertIn(part, message)


if __name__ == '__main__':
    unittest.main()
