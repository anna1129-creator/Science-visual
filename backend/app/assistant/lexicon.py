"""명령 어시스턴트가 알아듣는 낱말(영어 · 한국어 · 중국어 · 일본어). 소문자로 비교한다."""

STREAMLINES = ("streamline", "stream line", "flow line", "유선", "흐름선", "流线", "流線")
GLYPHS = ("arrow", "glyph", "quiver", "vector field", "화살표", "벡터장", "벡터 필드", "箭头", "矢量场", "矢印", "ベクトル場")
CONTOUR = ("isosurface", "iso-surface", "contour", "등값면", "등위면", "등고", "等值面", "等值线", "等値面", "等高")
SLICE = ("slice", "cross section", "cross-section", "단면", "자른", "切片", "截面", "剖面", "断面")
THRESHOLD = ("threshold", "임계", "문턱", "阈值", "しきい値", "閾値")
VOLUME = ("volume render", "volume", "볼륨", "체적", "体渲染", "体绘制", "ボリューム")
OUTLIERS = ("outlier", "anomaly", "anomalies", "이상값", "이상치", "튀는 값", "异常值", "离群", "外れ値", "異常値")
SHOW = ("show", "display", "visualize", "visualise", "plot", "color by", "colour by", "map",
        "보여", "시각화", "표현", "표시", "나타내", "显示", "可视化", "表示", "可視化", "見せ", "描画")

QUANTITIES = {
    "velocity": (("velocity", "speed", "flow", "속도", "유속", "흐름", "速度", "流速", "流动", "流れ"),
                 {"u", "v", "vel", "velocity", "speed", "flow", "uvw"}),
    "pressure": (("pressure", "압력", "压力", "圧力"), {"p", "pressure", "press", "pres"}),
    "temperature": (("temperature", "온도", "温度", "気温"), {"t", "temp", "temperature"}),
    "density": (("density", "밀도", "密度"), {"rho", "density", "dens"}),
}

BLUE = ("blue", "파란", "파랑", "청색", "푸른", "蓝", "藍", "青")
RED = ("red", "빨간", "빨강", "붉은", "적색", "红", "紅", "赤")
GRAY = ("grayscale", "greyscale", "gray", "grey", "흑백", "회색", "灰度", "灰色", "グレー", "白黒")
HEAT = ("heat", "inferno", "열지도", "热图", "ヒートマップ")
NAMED_MAPS = ("viridis", "plasma", "inferno", "cividis", "coolwarm")

BACKGROUND = ("background", "배경", "背景")
WHITE = ("white", "흰", "하얀", "백색", "白")
DARK = ("black", "dark", "검은", "검정", "어두운", "黑", "黒", "暗")

GRID = ("grid", "그리드", "격자", "网格", "グリッド")
AXES = ("axes", "axis line", "좌표축", "坐标轴", "座標軸")
OFF = ("off", "hide", "remove", "without", "끄", "꺼", "숨기", "숨겨", "없애", "빼", "关", "隐藏", "去掉", "消", "非表示", "なし")
ON = ("on", "show", "켜", "보이", "显示", "打开", "表示", "つけ")

PAPER = ("paper", "publication", "journal", "논문", "论文", "論文")
PRESENTATION = ("presentation", "slide", "발표", "演示", "汇报", "プレゼン", "発表")
CINEMATIC = ("cinematic", "movie look", "시네마", "영화 같", "电影感", "シネマ", "映画")

FRONT = ("front", "정면", "앞에서", "正面", "前面")
TOP = ("top view", "from above", "위에서", "평면도", "俯视", "顶视", "上から", "上面")
SIDE = ("side", "측면", "옆에서", "侧面", "側面", "横から")
ISO = ("isometric", "등각", "等轴", "等角")
FIT = ("fit", "zoom to", "전체 맞춤", "전체 보기", "全部显示", "全体", "フィット")

RENDER = ("render", "4k", "1080p", "mp4", "video", "movie", "렌더", "영상", "동영상", "渲染", "视频", "影片", "レンダ", "動画")
ANIMATION = ("animation", "animate", "애니메이션", "움직임", "动画", "アニメーション")
FIGURE = ("figure", "svg", "pdf", "tiff", "피규어", "插图", "图表", "図版")
PARTICLE = ("particle", "입자", "粒子")
VORTICITY = ("vorticity", "와도", "소용돌이도", "涡量", "渦度")
HELP = ("help", "what can", "도움", "뭘 할 수", "帮助", "能做什么", "ヘルプ", "何ができ")

ABOVE = ("above", "over", "greater than", "more than", "at least", ">", "이상", "초과", "넘는", "以上", "大于", "超过", "より大き")
BELOW = ("below", "under", "less than", "at most", "<", "이하", "미만", "以下", "小于", "低于", "より小さ", "未満")
BETWEEN = ("between", "사이", "之间", "の間", "から", "부터", "到", "~", "–")
