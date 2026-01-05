import cv2
import platform
import os

class CameraGrid:
    def __init__(self):
        self.cap = None
        self.valid = False
        self.is_file = False
        self.open_source(0) 

    def open_source(self, source):
        if self.cap: self.cap.release()
        try:
            if isinstance(source, str) and os.path.exists(source):
                self.cap = cv2.VideoCapture(source)
                self.is_file = True
                print(f"🎥 Playing Video: {source}")
            else:
                idx = 0 if not isinstance(source, int) else source
                if platform.system() == 'Windows': self.cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
                else: self.cap = cv2.VideoCapture(idx)
                self.is_file = False
                print(f"🎥 Live Camera: {idx}")

            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
            if self.cap.isOpened(): self.valid = True
            else: self.valid = False
        except: self.valid = False

    def update_slot_with_upload(self, filepath):
        self.open_source(filepath)

    def get_grid_frame(self):
        if not self.valid: return False, None
        ret, frame = self.cap.read()
        if self.is_file and not ret:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ret, frame = self.cap.read()
        return ret, frame

    def release(self):
        if self.cap: self.cap.release()