"""Generates samples/object_detection_survey.pdf (a synthetic, text-based, two-page PDF)."""
from pathlib import Path
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

S = getSampleStyleSheet()
page1 = [
    ("Title", "Object Detection with Deep Neural Networks"),
    ("Italic", "Synthetic sample document written for HyperCard Reborn demonstrations. It is not a real publication."),
    ("Heading2", "Abstract"),
    ("BodyText", "Object detection is the task of locating and classifying objects in an image. Object detection is a key perception "
     "component for autonomous robots because detected objects must be avoided or manipulated. This paper compares two families of "
     "detectors on the COCO dataset: two-stage detectors and single-stage detectors."),
    ("Heading2", "Methods"),
    ("BodyText", "Faster R-CNN is a two-stage detector that first proposes regions and then classifies each region. The Faster R-CNN "
     "method is accurate but slower than single-stage methods. YOLO is a single-stage detector that predicts boxes and classes in a "
     "single forward pass. The YOLO method is designed for real-time detection."),
    ("BodyText", "Non-maximum suppression removes duplicate boxes that cover the same object. Non-maximum suppression is applied "
     "after both Faster R-CNN and YOLO produce their predictions."),
]
page2 = [
    ("Heading2", "Evaluation"),
    ("BodyText", "We evaluate every detector on the COCO dataset, a large benchmark of everyday scenes with annotated object instances. "
     "The COCO dataset reports mean average precision (mAP) over many object categories."),
    ("BodyText", "We show that Faster R-CNN achieves a mAP of 42.0 on the COCO dataset, while YOLO achieves a mAP of 37.5. YOLO runs at "
     "45 fps on a GPU, and Faster R-CNN runs at 9 fps. Results indicate that YOLO is the better choice when latency matters."),
    ("Heading2", "Conclusion"),
    ("BodyText", "Detected objects can be inserted into the SLAM map as landmarks, and path planning can use them to avoid obstacles. "
     "Object detection therefore connects perception to navigation."),
]
out = Path(__file__).resolve().parent.parent / "samples" / "object_detection_survey.pdf"
doc = SimpleDocTemplate(str(out), pagesize=A4)
story = []
for style, text in page1: story += [Paragraph(text, S[style]), Spacer(1, 10)]
story.append(PageBreak())
for style, text in page2: story += [Paragraph(text, S[style]), Spacer(1, 10)]
doc.build(story)
print("wrote", out)
