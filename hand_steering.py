import cv2
import threading

import mediapipe as mp
import math
import numpy as np
import time
from pynput.keyboard import Key, Controller




class KeyHandler:
    """Simplified steering handler with angle-based tap intervals and smoothing"""
    
    def __init__(self):
        self.keyboard = Controller()
        self.active_keys = set()
        
        # Steering parameters
        self.STEERING_LIMIT = 50.0       # 50° max rotation
        self.DEADZONE = 8.0              # Deadzone to ignore small movements
        self.BASE_TAP_INTERVAL = 0.20    # Base interval between taps (seconds)
        self.MIN_TAP_INTERVAL = 0.05     # Minimum interval between taps
        self.TAP_DURATION = 0.05         # How long each key press lasts
        self.SMOOTHING_FACTOR = 0.2      # EMA smoothing factor
        
        # Steering state
        self.last_tap_time = 0
        self.filtered_angle = 0
        self.current_direction = 0       # -1 = left, 0 = none, 1 = right

    def _press_key(self, key):
        if key not in self.active_keys:
            self.keyboard.press(key)
            self.active_keys.add(key)

    def _release_key(self, key):
        if key in self.active_keys:
            self.keyboard.release(key)
            self.active_keys.remove(key)

    def _release_all_steering_keys(self):
        if Key.left in self.active_keys:
            self._release_key(Key.left)
        if Key.right in self.active_keys:
            self._release_key(Key.right)
        self.current_direction = 0

    def _smooth_angle(self, new_angle):
        """Apply exponential smoothing to angle readings"""
        self.filtered_angle = (self.SMOOTHING_FACTOR * new_angle + 
                              (1 - self.SMOOTHING_FACTOR) * self.filtered_angle)
        return self.filtered_angle

    def _get_tap_interval(self, angle):
        """Calculate tap interval based on steering angle"""
        # Larger angle = shorter interval (faster tapping)
        abs_angle = abs(angle)
        if abs_angle < self.DEADZONE:
            return float('inf')  # No tapping in deadzone
        
        # Scale from deadzone to max angle
        effective_angle = abs_angle - self.DEADZONE
        max_effective = self.STEERING_LIMIT - self.DEADZONE
        ratio = min(effective_angle / max_effective, 1.0)
        
        return self.BASE_TAP_INTERVAL - ratio * (self.BASE_TAP_INTERVAL - self.MIN_TAP_INTERVAL)

    def _tap_key(self, key):
        """Press and release a key with proper timing"""
        self._press_key(key)
        
        # Schedule key release in a separate thread
        def release():
            time.sleep(self.TAP_DURATION)
            self._release_key(key)
            
        threading.Thread(target=release, daemon=True).start()

    def send_steering(self, raw_angle):
        """Steering using angle-based tap intervals with corrected inversion"""
        now = time.time()
        
        # Apply smoothing to the raw angle
        smoothed_angle = self._smooth_angle(raw_angle)
        
        # Check deadzone
        if abs(smoothed_angle) < self.DEADZONE:
            self._release_all_steering_keys()
            return True
        
        # CORRECTED DIRECTION LOGIC (inversion fix)
        # Positive angle should turn left, negative should turn right
        new_direction = -1 if smoothed_angle > 0 else 1
        
        # Handle direction changes
        if new_direction != self.current_direction:
            self._release_all_steering_keys()
            self.current_direction = new_direction
            self.last_tap_time = 0  # Reset timing for new direction
        
        # Calculate next tap timing based on angle
        tap_interval = self._get_tap_interval(smoothed_angle)
        
        # Execute tap if enough time has passed
        if now - self.last_tap_time >= tap_interval:
            # CORRECTED KEY MAPPING
            key = Key.left if self.current_direction == -1 else Key.right
            self._tap_key(key)
            self.last_tap_time = now
            
        return True

         
    def send_reverse(self, active=True):
     if active:
                 
             self._press_key(Key.down)
           
     else:
             self._release_key(Key.down)

    def send_nitro(self, active=True):
        if active:
            self._press_key(Key.space)
        else:
            
            self._release_key(Key.space)


# Your original Steering class (unchanged)
class Steering:
    def __init__(self, max_num_hands=2, detection_confidence=0.4, tracking_confidence=0.4):
        self.mp_hands = mp.solutions.hands
        self.hands = self.mp_hands.Hands(
            max_num_hands=max_num_hands,
            min_detection_confidence=detection_confidence,
            min_tracking_confidence=tracking_confidence
        )
        self.mp_drawing = mp.solutions.drawing_utils
    
    def overlay_rotated_circle(self, frame, circle_img, center, angle, scale=1.0):
        if circle_img.shape[2] == 3:
            circle_img = cv2.cvtColor(circle_img, cv2.COLOR_BGR2BGRA)

        h, w = circle_img.shape[:2]

        # Rotate image
        M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, scale)
        rotated = cv2.warpAffine(circle_img, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_TRANSPARENT)

        # Create circular mask
        mask = np.zeros((h, w), dtype=np.uint8)
        cv2.circle(mask, (w // 2, h // 2), min(w, h) // 2, 255, -1)

        # Apply mask to alpha channel
        rotated[:, :, 3] = cv2.bitwise_and(rotated[:, :, 3], mask)

        # Position in frame
        x, y = int(center[0] - w / 2), int(center[1] - h / 2)

        # Overlay with alpha blending
        alpha = rotated[:, :, 3] / 255.0
        for c in range(3):
            frame[y:y+h, x:x+w, c] = (
                alpha * rotated[:, :, c] + (1 - alpha) * frame[y:y+h, x:x+w, c]

            )
        return frame
    
    def signed_angle_3pts(self, A, B, C):
        BA = np.array(A) - np.array(B)
        BC = np.array(C) - np.array(B)

        # Dot and cross products
        dot_product = np.dot(BA, BC)
        cross_product = BA[0] * BC[1] - BA[1] * BC[0]

        # atan2 gives signed angle in radians (-pi to pi)
        angle_rad = math.atan2(cross_product, dot_product)
        angle_deg = math.degrees(angle_rad)

        return angle_deg
    
    def detect(self, frame):
        lm_list = []
        """Detect hands and draw landmarks on the frame."""
        # Convert BGR to RGB
        image_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w, _ = frame.shape
        
        # Process frame and detect hands
        results = self.hands.process(image_rgb)

        if results.multi_hand_landmarks:
            for hand_landmarks in results.multi_hand_landmarks:
                for id, lm in enumerate(hand_landmarks.landmark):
                    cx, cy = int(lm.x * w), int(lm.y * h)
                    lm_list.append((id, cx, cy))
            return lm_list
        else:
            return None
    
    def getGearAceleration(self, lm_list):
        return self.check(lm_list, 17, 20, 15), self.check(lm_list, 5, 8, 15)
        
    def check(self, lm_list, pt1, pt2, threshold):
        def euclidean_distance(p1, p2):
            return int(math.sqrt((p1[0] - p2[0])**2 + (p1[1] - p2[1])**2))
        
        if lm_list and len(lm_list) > max(pt1, pt2):
            pinky_mcp = lm_list[pt1][1:]
            pinky_tip = lm_list[pt2][1:]
            return euclidean_distance(pinky_mcp, pinky_tip) > threshold
        else:
            return False
       
    def getRotation(self, frame, lm_list, circle_img, draw=False):
        h, w, _ = frame.shape
        center = (w/2, h/2)
        
        if lm_list and len(lm_list) > 21:
            point1 = lm_list[0][1:]
            point2 = lm_list[21][1:]
            
            if point1[0] > center[0]:
                point2 = lm_list[0][1:]
                point1 = lm_list[21][1:]

            midpoint = (int((point1[0]+point2[0])/2), int((point1[1]+point2[1])/2))    
            x1, y1 = midpoint 
            extreme = (w, y1)
            angle = int(self.signed_angle_3pts(point2, midpoint, extreme))
            
            if draw:
                cv2.putText(frame, str(angle), (30, 60),
                           cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
                cv2.line(frame, midpoint, extreme, (255, 0, 0), 5)        
                cv2.line(frame, point1, point2, (0, 255, 0), 5)
                cv2.circle(frame, point1, 10, (0, 0, 255), -1)
                cv2.circle(frame, point2, 10, (0, 0, 255), -1)
                cv2.circle(frame, midpoint, 10, (255, 255, 255), -1)
            
            frame = self.overlay_rotated_circle(frame, circle_img, center, angle, scale=1.0)
            
            return frame, angle
        else:
            return frame, None 

    def close(self):
        self.hands.close()

if __name__ == "__main__":
    # Initialize camera
    cap = cv2.VideoCapture(0)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 320)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 180)

    
    # Initialize your original steering detector
    detector = Steering()
    
    # Initialize the new key handler
    key_handler = KeyHandler()
    
    # Load steering wheel image
    circle_img = None
    try:
        circle_img = cv2.imread("hand-steering\steering.png", cv2.IMREAD_UNCHANGED)
        if circle_img is not None:
            circle_img = cv2.resize(circle_img, (120, 120))
    except:
        pass
    
    # Create default steering wheel if not found
    if circle_img is None:
        circle_img = np.zeros((240, 240, 4), dtype=np.uint8)
        cv2.circle(circle_img, (120, 120), 100, (255, 255, 255, 255), 8)
        cv2.circle(circle_img, (120, 120), 20, (255, 255, 255, 255), -1)
    
    print("Hand steering started with pynput!")
    print("Make sure Asphalt 8 is focused and in windowed mode")
    print("ESC to quit")
    
    while True:
        ret, frame = cap.read()
        if not ret:
            break

        frame = cv2.flip(frame, 1)
        lm_list = detector.detect(frame)
        
        if lm_list:
            # Use your original getRotation method
            frame, rot = detector.getRotation(frame, lm_list, circle_img, draw=False)
            
            # Send steering input using the new KeyHandler
            if rot and abs(rot) > 5:  # Dead zone
                success = key_handler.send_steering(rot)
                if success:
                    direction = "LEFT" if rot > 0 else "RIGHT"
                    cv2.putText(frame, f"STEERING {direction}", (30, 20),
                               cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
            
            # Use your original getGearAceleration method
            arriere, nitro = detector.getGearAceleration(lm_list)
            if arriere:
                cv2.putText(frame, "R", (30, 100),
                               cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 3)
            else :
                cv2.putText(frame, "D", (30, 100),
                               cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 0, 0), 3)
            if nitro :
               cv2.putText(frame, "nitro", (30, 150),
                               cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 0, 0), 3)

            
            # Display rotation angle
            cv2.putText(frame, str(rot), (30, 60),
                       cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
            
            # Handle reverse using KeyHandler
         
            key_handler.send_reverse( arriere)
                
               
              
            # Handle nitro using KeyHandler
         
            key_handler.send_nitro( nitro)
                
                

        cv2.imshow("Hand Detection", frame)
        if cv2.waitKey(1) & 0xFF == 27:  # ESC to quit
            break

    detector.close()
    cap.release()
    cv2.destroyAllWindows()