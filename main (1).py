import cv2
import numpy as np
from camera_feed import CameraGrid
from zones import ZoneManager
from ultralytics import YOLO 
import backend
import time

def main():
    print("Loading AI...")
    model = YOLO('yolov8n.pt')  
    backend.start_server()

    cam = CameraGrid()
    zm = ZoneManager()

    heatmap_accum = np.zeros((720, 1280), dtype=np.float32)

    print("\n--- SYSTEM STARTED ---")
    print("👉 Go to: http://127.0.0.1:5000/dashboard.html")

    while True:
        if backend.state["live"]["new_video_path"]:
            path = backend.state["live"]["new_video_path"]
            cam.update_slot_with_upload(path)
            backend.state["live"]["new_video_path"] = None

        ret, frame = cam.get_grid_frame()
        if not ret or frame is None: continue
        
        frame = cv2.resize(frame, (1280, 720))
        heatmap_accum = np.maximum(heatmap_accum - 0.5, 0)

        results = model.track(frame, persist=True, verbose=False, classes=[0], conf=0.3, tracker="bytetrack.yaml")
        tracks_for_zones = []   
        boxes_for_drawing = []  

        if results[0].boxes.id is not None:
            boxes = results[0].boxes.xywh.cpu()
            ids = results[0].boxes.id.int().cpu().tolist()
            for box, tid in zip(boxes, ids):
                x, y, w, h = box
                cx, cy = int(x), int(y)
                safe_cx = min(max(cx, 0), 1279); safe_cy = min(max(cy, 0), 719)
                heatmap_accum[safe_cy, safe_cx] += 15.0
                tracks_for_zones.append([tid, cx, cy])
                x1, y1 = int(x - w/2), int(y - h/2); x2, y2 = int(x + w/2), int(y + h/2)
                boxes_for_drawing.append({"id": tid, "coords": (x1, y1, x2, y2), "centroid": (cx, cy)})

        zm.process_tracking(tracks_for_zones)
        
        backend.state["live"]["people"] = len(tracks_for_zones)
        backend.state["live"]["zone_occupancy"] = sum(zm.poly_counts.values())
        backend.state["live"]["zones"] = zm.poly_counts.copy()

        frame = zm.draw_interface(frame)
        
        if backend.state["settings"]["heatmap_enabled"]:
            norm = cv2.normalize(heatmap_accum, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
            blur = cv2.GaussianBlur(norm, (51, 51), 0)
            cmap = cv2.applyColorMap(blur, cv2.COLORMAP_JET)
            frame = cv2.addWeighted(frame, 0.6, cmap, 0.4, 0)

        for b in boxes_for_drawing:
            col = (0, 255, 0) if b['id'] in zm.current_inside_ids else (255, 0, 0)
            cv2.rectangle(frame, b['coords'][0:2], b['coords'][2:4], col, 2)
            cv2.circle(frame, b['centroid'], 5, (0, 255, 255), -1) 
            cv2.putText(frame, f"ID:{b['id']}", (b['coords'][0], b['coords'][1]-10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, col, 2)

        backend.update_frame(frame)

    cam.release()

if __name__ == "__main__":
    main()