"""Petits dessins vectoriels des guides, intégrés aux pages sans requête réseau."""

SHAPES = {
    "native": """
    <g transform="rotate(-10 101 81)" stroke-width="5">
    <path d="M81 27H120V47C120 62 141 66 141 86V129Q141 143 127 143H74Q60 143 60 129V86C60 66 81 62 81 47Z" fill="#fff"/>
    <path d="M61 88Q82 78 102 87T141 86V125H61Z" fill="#9ecaff"/>
    <rect x="76" y="13" width="49" height="21" rx="6" fill="#6897ff"/>
    <path d="M88 19V27M101 19V27M114 19V27M75 76L85 64"/>
    <path d="M101 85Q76 115 101 117Q126 115 101 85Z" fill="#fff"/></g>""",
    "cfm": """
    <g stroke-width="5"><path d="M43 40H154L112 97V113L86 123V97Z" fill="#d0bcff"/>
    <path d="M47 48H150L138 65H59Z" fill="#fff"/>
    <rect x="36" y="27" width="125" height="17" rx="8" fill="#9273ff"/>
    <path d="M71 51L78 62M92 51L99 62M113 51L120 62M125 75H72"/>
    <path d="M99 123Q78 147 99 148Q120 147 99 123Z" fill="#70dbf2"/>
    <circle cx="65" cy="15" r="6" fill="#ffbc3d"/><circle cx="129" cy="12" r="7" fill="#9be3de"/></g>""",
    "basique": """
    <g transform="rotate(8 100 80)" stroke-width="5">
    <path d="M61 45H139Q155 54 155 68V127Q155 142 100 142T45 127V68Q45 54 61 45Z" fill="#fff"/>
    <rect x="49" y="21" width="102" height="26" rx="5" fill="#ffb448"/>
    <path d="M64 29V38M82 29V38M100 29V38M118 29V38M136 29V38"/>
    <path d="M45 68Q100 77 155 68V119Q100 129 45 119Z" fill="#ffe080"/>
    <path d="M74 86L84 111H93L100 97L107 111H116L126 86H115L111 98L104 86H96L89 98L85 86Z" fill="#101c38"/></g>""",
    "vegan": """
    <g stroke-width="5">
    <path d="M89 91Q45 84 47 27Q104 28 98 88" fill="#91df85"/>
    <path d="M94 87Q68 25 144 15Q149 66 94 87Z" fill="#58c994"/>
    <path d="M65 47L91 86Q101 65 124 36"/>
    <path d="M36 125Q48 83 92 83Q134 85 161 59Q167 117 117 134Q75 150 36 125Z" fill="#55bd78"/>
    <circle cx="70" cy="114" r="14" fill="#d9ff86"/><circle cx="104" cy="110" r="14" fill="#d9ff86"/>
    <circle cx="135" cy="96" r="12" fill="#d9ff86"/></g>""",
    "autre": """
    <g stroke-width="5"><path d="M38 81Q78 6 120 81Z" fill="white"/>
    <path d="M117 79L174 43Q188 44 182 59L120 99Z" fill="#ffa8ba"/>
    <path d="M26 79H131L118 129Q83 143 40 129Z" fill="#ff94a0"/>
    <path d="M48 95L54 116" stroke="white" stroke-width="9"/></g>""",
    "marche": """
    <circle cx="102" cy="82" r="56" fill="#6689ff"/>
    <ellipse cx="102" cy="82" rx="27" ry="56"/>
    <path d="M46 82H158M55 52Q102 70 149 52M55 112Q102 94 149 112"/>
    <path d="M24 111L52 79L79 95L125 41L139 54L164 22M139 24L165 20L166 47"
          stroke="#101c38" stroke-width="12"/>
    <path d="M24 111L52 79L79 95L125 41L139 54L164 22M139 24L165 20L166 47"
          stroke="#c6f855" stroke-width="5"/>
    <g transform="rotate(-12 146 115)"><circle cx="146" cy="115" r="27" fill="#ffce55"/>
    <path d="M154 102C134 92 126 136 153 128M131 112H150M131 119H148"/></g>""",
    "soja-whey": """
    <g transform="rotate(-10 94 80)">
    <path d="M55 38H127V50Q141 56 141 69V131Q139 143 91 143T41 131V69Q41 56 55 50Z" fill="white"/>
    <rect x="49" y="21" width="84" height="22" rx="5" fill="#8ca7ff"/>
    <path d="M60 28V36M72 28V36M84 28V36M96 28V36M108 28V36M120 28V36"/>
    <path d="M41 69Q91 76 141 69V120Q91 127 41 120Z" fill="#c6f855"/>
    <path d="M67 83L78 111H86L92 98L98 111H106L117 83H105L101 96L95 83H89L82 96L78 83Z" fill="#101c38"/></g>
    <path d="M113 141Q104 118 130 106Q134 87 154 86L171 61Q189 109 155 134Q143 145 113 141Z" fill="#73ce89"/>
    <circle cx="129" cy="125" r="10" fill="#deff90"/><circle cx="150" cy="106" r="10" fill="#deff90"/>""",
    "creatine": """
    <path d="M41 70H135V130Q131 145 88 145T41 130Z" fill="white"/>
    <rect x="35" y="55" width="106" height="22" rx="6" fill="#9d8aff"/>
    <path d="M41 87H135V129H41Z" fill="#c2afff"/>
    <path d="M88 89L70 111H86L83 126L105 102H90L96 89Z" fill="#ffdf52"/>
    <g transform="rotate(18 125 40)"><path d="M120 31H175Q185 36 175 43H120Z" fill="#fff"/>
    <path d="M64 30Q95 -7 126 30Z" fill="white"/>
    <path d="M60 30H130L122 54H70Z" fill="#95adff"/></g>
    <path d="M150 136L168 109L181 132Z" fill="white"/><circle cx="161" cy="94" r="3" fill="white"/>""",
    "omega-3": """
    <g transform="rotate(13 87 80)"><rect x="42" y="32" width="86" height="111" rx="22" fill="#ffb745"/>
    <rect x="49" y="16" width="72" height="25" rx="5" fill="white"/>
    <path d="M42 60H128V121H42Z" fill="#fff4cc"/>
    <path d="M58 90Q79 63 102 90Q79 117 58 90L50 100V80Z" fill="#7197ff"/>
    <circle cx="89" cy="89" r="2" fill="#101c38"/></g>
    <g transform="rotate(33 144 107)"><rect x="127" y="65" width="32" height="63" rx="16" fill="#ff962c"/>
    <path d="M136 95V82Q136 76 142 75" stroke="white" stroke-width="5"/></g>
    <ellipse cx="145" cy="134" rx="31" ry="14" fill="#ffcb4d"/>
    <path d="M126 131Q133 126 145 127" stroke="white" stroke-width="5"/>""",
    "analyses": """
    <g transform="rotate(-9 92 80)"><rect x="43" y="24" width="98" height="119" rx="9" fill="#8da9ff"/>
    <rect x="51" y="32" width="82" height="103" rx="4" fill="white"/>
    <rect x="72" y="17" width="40" height="22" rx="6" fill="#ffca55"/>
    <path d="M64 55H116M64 68H97M64 81H80M64 94H76M64 107H75"/></g>
    <path d="M144 114L171 141" stroke-width="15"/>
    <circle cx="121" cy="93" r="39" fill="#77d7bf"/><circle cx="121" cy="93" r="30" fill="#edfff8"/>
    <path d="M106 93L117 104L137 82" stroke-width="7"/>"""
}


def draw(slug):
    return f"""<svg class="drawing" viewBox="0 0 200 162" aria-hidden="true">
    <g fill="none" stroke="#101c38" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round">
    <path d="M21 43H39M30 34V52M156 58H170M163 51V65" stroke-width="3"/>
    <ellipse cx="103" cy="144" rx="73" ry="6" fill="#101c38" opacity=".12" stroke="none"/>
    {SHAPES[slug]}</g></svg>"""
