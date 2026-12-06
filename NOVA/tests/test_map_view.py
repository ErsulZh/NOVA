import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'controllers' / 'nova_controller'))
import nova_layout as L
from nova_dashboard import Dashboard


class Value:
    def __init__(self, value): self.value = value
    def get(self): return self.value


class Canvas:
    def __init__(self): self.items = []
    def delete(self, *args): self.items = []
    def winfo_width(self): return 400
    def winfo_height(self): return 270
    def create_rectangle(self, *args, **kw): self.items.append(('rectangle', args, kw))
    def create_text(self, *args, **kw): self.items.append(('text', args, kw))
    def create_oval(self, *args, **kw): self.items.append(('oval', args, kw))
    def create_line(self, *args, **kw): self.items.append(('line', args, kw))


class MapTests(unittest.TestCase):
    def panel(self, odometry=False):
        panel = Dashboard.__new__(Dashboard)
        panel.canvas = Canvas(); panel.show_odom = Value(odometry); panel.map = (L.WALLS, L.FURNITURE, L.DOCK_STATION)
        return panel

    def test_robot_human_rooms_and_ground_truth_path_share_coordinates(self):
        p = self.panel(); robot = (3.35, 1.88, .4); human = (-3.35, -2.43)
        p._draw_map({'pose': robot, 'human': human, 'path': [(0, 0), robot[:2]], 'odom_path': [(0, 0), (-1, 0)]})
        texts = {kw.get('text'): args for kind, args, kw in p.canvas.items if kind == 'text'}
        self.assertTrue({'R', 'H', 'СПАЛЬНЯ', 'ВАННАЯ', 'ТУАЛЕТ', 'ГОСТИНАЯ', 'КУХНЯ'} <= texts.keys())
        # The robot in the screenshot's toilet must be in the upper-right room;
        # the resident sitting in the living room must be lower-left.
        self.assertGreater(texts['R'][0], 200); self.assertLess(texts['R'][1], 135)
        self.assertLess(texts['H'][0], 200); self.assertGreater(texts['H'][1], 135)
        path = next(args for kind, args, kw in p.canvas.items if kind == 'line' and kw.get('fill') == '#70ad86')
        self.assertAlmostEqual(path[-2], texts['R'][0]); self.assertAlmostEqual(path[-1], texts['R'][1])
        self.assertFalse(any(kw.get('fill') == '#aa6ac1' for _, _, kw in p.canvas.items))

    def test_encoder_path_is_optional_and_visually_distinct(self):
        p = self.panel(True)
        p._draw_map({'pose': (0, 0, 0), 'path': [(0, 0), (1, 0)], 'odom_path': [(0, 0), (.5, .2)]})
        lines = [(kw.get('fill'), kw.get('dash')) for kind, _, kw in p.canvas.items if kind == 'line']
        self.assertIn(('#70ad86', None), lines)
        self.assertIn(('#aa6ac1', (3, 3)), lines)


if __name__ == '__main__': unittest.main()
