import cv2
import json
import os
import numpy as np
import backend 

class ZoneManager:
    def __init__(self, scene_name="Default"):
        self.scene_name = scene_name
        self.filepath = "zones.json" 
        self.zones = []
        self.track_history = {}  
        self.line_counts = {}    
        self.poly_counts = {}    
        self.current_inside_ids = set()
        self.line_crossed_ids = {} 
        
        self.sync_zones_from_backend()

    def sync_zones_from_backend(self):
        """Reloads zones from backend state to reflect dashboard changes"""
        if backend.state.get("camera_zones"):
            self.zones = backend.state["camera_zones"]
            for z in self.zones:
                if z['id'] not in self.poly_counts:
                    self.poly_counts[z['id']] = 0
                    self.line_counts[z['id']] = 0
                    self.line_crossed_ids[z['id']] = set()
        else:
            self.zones = []

    def intersect(self, A, B, C, D):
        def ccw(A,B,C): return (C[1]-A[1]) * (B[0]-A[0]) > (B[1]-A[1]) * (C[0]-A[0])
        return ccw(A,C,D) != ccw(B,C,D) and ccw(A,B,C) != ccw(A,B,D)

    def process_tracking(self, tracks):
        self.sync_zones_from_backend()
        
        self.current_inside_ids.clear()
        
        for z in self.zones:
            if z['type'] == 'POLY': 
                if z['id'] not in self.poly_counts: self.poly_counts[z['id']] = 0
                self.poly_counts[z['id']] = 0

        for track_id, x, y in tracks:
            curr_point = (x, y)
            
            for z in self.zones:
                if z['type'] == 'POLY':
                    pts = np.array(z['points'], np.int32)
                    if cv2.pointPolygonTest(pts, curr_point, False) >= 0:
                        self.poly_counts[z['id']] += 1
                        self.current_inside_ids.add(track_id)

            if track_id in self.track_history:
                prev_point = self.track_history[track_id]
                for z in self.zones:
                    if z['type'] == 'LINE':
                        p1, p2 = tuple(z['points'][0]), tuple(z['points'][1])
                        if self.intersect(prev_point, curr_point, p1, p2):
                            if z['id'] not in self.line_crossed_ids: self.line_crossed_ids[z['id']] = set()
                            if track_id not in self.line_crossed_ids[z['id']]:
                                self.line_counts[z['id']] += 1
                                self.line_crossed_ids[z['id']].add(track_id)
            
            self.track_history[track_id] = curr_point

    def draw_interface(self, frame):
        for z in self.zones:
            col = (0, 255, 0)
            count = self.line_counts.get(z['id'], 0) if z['type'] == 'LINE' else self.poly_counts.get(z['id'], 0)
            
            if z['type'] == 'LINE':
                p1, p2 = tuple(z['points'][0]), tuple(z['points'][1])
                cv2.line(frame, p1, p2, col, 3)
                cv2.putText(frame, f"L{z['id']}: {count}", p1, cv2.FONT_HERSHEY_SIMPLEX, 0.6, col, 2)
            else:
                pts = np.array(z['points'], np.int32)
                cv2.polylines(frame, [pts], True, col, 2)
                m = cv2.moments(pts)
                if m["m00"] != 0:
                    cx, cy = int(m["m10"]/m["m00"]), int(m["m01"]/m["m00"])
                    cv2.putText(frame, f"Z{z['id']}: {count}", (cx, cy), cv2.FONT_HERSHEY_SIMPLEX, 0.6, col, 2)
        return frame