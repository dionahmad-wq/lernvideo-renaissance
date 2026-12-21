"""Look des Lernvideos: Format, Farben (Biologie: Grün/Türkis), Schriften."""
from PIL import ImageFont

W, H, FPS = 1920, 1080, 30

BG1, BG2 = (10, 18, 22), (14, 32, 36)
GREEN, TEAL = (62, 224, 140), (34, 211, 197)
WHITE, GREY = (245, 248, 248), (150, 170, 175)
YELLOW, ORANGE, RED = (255, 209, 102), (255, 150, 70), (255, 99, 99)
BLUE, PURPLE = (90, 170, 255), (190, 130, 255)
CARD, CARD2 = (22, 38, 44), (28, 46, 52)

FONTDIR = "/usr/share/fonts/opentype/inter/"


def font(weight, size):
    try:
        return ImageFont.truetype(FONTDIR + f"Inter-{weight}.otf", size)
    except OSError:  # Ersatzschrift
        name = "DejaVuSans-Bold.ttf" if weight in ("Bold", "Black", "ExtraBold", "SemiBold") else "DejaVuSans.ttf"
        return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/" + name, size)


F_TAG, F_TAGBIG = font("Bold", 26), font("Black", 44)
F_TITLE, F_HUGE, F_CHAP = font("Black", 76), font("Black", 118), font("Black", 96)
F_LEAD = font("SemiBold", 44)
F_SUB = font("SemiBold", 40)
F_BULLET, F_BULLET_L, F_BADGE = font("Bold", 44), font("Bold", 52), font("Black", 30)
F_CHIP = font("Bold", 34)
F_CREDIT = font("Medium", 17)
F_LABEL, F_LABEL_S = font("Bold", 30), font("SemiBold", 22)
F_TH, F_TD, F_TD_B = font("Black", 34), font("SemiBold", 34), font("Bold", 36)
F_TERM, F_EXPL = font("Black", 42), font("SemiBold", 34)
F_MERK = font("Black", 60)
F_Q, F_Q_B = font("Medium", 22), font("Bold", 26)
F_ANIM, F_ANIM_S, F_ANIM_B = font("Bold", 32), font("SemiBold", 26), font("Black", 40)
