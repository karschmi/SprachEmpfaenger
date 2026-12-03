"""Source-level check of the vision path: synthetic image -> vision.ask_mistral."""
import sys
from PIL import Image, ImageDraw

sys.path.insert(0, r"C:\Users\schmitt\Documents\mute_flow")
from mute_flow import vision

img = Image.new("RGB", (400, 200), "white")
d = ImageDraw.Draw(img)
d.rectangle([20, 60, 120, 160], fill="red", outline="black")
d.text((160, 100), "2 + 3 = ?", fill="black")

answer = vision.ask_mistral(img, "What arithmetic problem is written in this image, and what is its answer?")
print("ANSWER:", answer)
