"""Person detection in the front camera frame - a study, separate from the training mode that uses the simulator's
coordinates of the person.

OpenCV's HOG + linear SVM pedestrian detector (Dalal-Triggs, trained on photos of real people). The resident of the
Webots house is a simple low-poly figure, so the detection rate measured here says little about real people and the
other way round; tests/run_person_detection.py measures it at known distances and angles. The detector runs on the
CPU, ~20-60 ms per 320x240 frame (upscaled x2 so that a person 2-3 m away is tall enough for the 64x128 window).
"""
import math

try:
    import cv2
    import numpy as np
except ImportError:                     # the controller works without OpenCV; detection is then unavailable
    cv2 = np = None

H_FOV = 1.05                           # front camera horizontal field of view, rad (modeling/build_house_world.py)


class PersonDetector:
    def __init__(self, scale=2., threshold=.3):
        self.ready = cv2 is not None
        self.scale, self.threshold = scale, threshold
        if self.ready:
            self.hog = cv2.HOGDescriptor(); self.hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
        self.last = []

    def detect_bgra(self, raw, width, height):
        """raw: Webots camera.getImage() bytes (BGRA). Returns [(x, y, w, h, score)] in the original image pixels."""
        if not self.ready or not raw: return []
        img = np.frombuffer(raw, np.uint8).reshape(height, width, 4)[:, :, :3]
        return self.detect(img)

    def detect(self, bgr):
        if not self.ready: return []
        big = cv2.resize(bgr, None, fx=self.scale, fy=self.scale, interpolation=cv2.INTER_LINEAR)
        rects, weights = self.hog.detectMultiScale(big, winStride=(8, 8), padding=(8, 8), scale=1.05)
        out = [(x / self.scale, y / self.scale, w / self.scale, h / self.scale, float(s))
               for (x, y, w, h), s in zip(rects, weights.ravel() if len(rects) else []) if s >= self.threshold]
        self.last = sorted(out, key=lambda r: -r[4])
        return self.last

    @staticmethod
    def bearing(box, width):
        """Horizontal angle of a detection relative to the camera axis (rad, left positive)."""
        cx = box[0] + box[2] / 2
        return -(cx / width - .5) * H_FOV
