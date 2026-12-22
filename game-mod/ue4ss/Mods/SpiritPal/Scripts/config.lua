-- SpiritPal 游戏内配置。改完重启游戏生效。
-- 距离单位：厘米（UE 单位）。角度：度。
return {
    Enabled = true,

    ---------------------------------------------------------------- 跟随
    Mode = "shoulder_right",    -- shoulder_right（右肩）/ shoulder_left（左肩）/ above（头顶）
    SideOffset = 110,           -- 离角色中心的横向距离（在肩膀外侧，别在头顶晃，原来 70）
    BackOffset = 15,            -- 往镜头方向退多少
    HeightOffset = 60,          -- 相对角色中心（腰部）的高度（大约肩膀高，原来 85）
    FlyZDeadband = 15,          -- 自己的飞行高度：角色上下在这个范围内（石子路）她不跟着颠
    FlyZFollow = 6.0,           -- 超出范围的部分每秒跟上的比例（台阶、坡）
    FlyZCenter = 0.5,           -- 范围内慢慢回中的比例
    FlyZAirSpeed = 280,         -- 角色上下速度超过这个（厘米/秒）算在空中（跳），这时她不跟（实机：150 时上台阶也算跳，她一直落在腰下）
    FlyZAirHold = 1.2,          -- 在空中最多不跟几秒（跳上台子、冲下坡以后就跟过去）
    FlyZLead = 0.3,             -- 爬台阶、上下坡时按爬升速度往前多算几分之一秒的高度（实测：爬台阶时她在腰的高度）
    FlyZLeadMax = 70,           -- 上面这个最多多算几厘米
    BodyClearance = 55,         -- 不穿进角色身体：飞的时候离角色中心至少这么远（厘米，水平；角色半身约 35 + 她半个身宽约 20）；0 = 关
    BodyAbove = 95,             -- 角色头顶在中心上方多高（她飞得比这还高就不管，可以从头顶飞过）
    BodyBelow = 100,            -- 角色脚底在中心下方多深
    AvoidObstacles = true,      -- 从角色到她的位置打射线，挡着竹子、墙就往角色这边收（每秒约 7 次）
    AvoidLift = 60,             -- 挡住时往上抬多少（厘米，台阶）
    AvoidSide = 25,             -- 挡住时横向收到离角色中心多远（右肩正上方）
    RunSideScale = 0.65,        -- 跑起来时横向距离收到多少（离远了冲刺时容易出画面）
    LeadMax = 60,               -- 跑动时最多往前领先多少厘米（冲刺时不跑到前方远处）
    LeadSeconds = 0.20,         -- 跑动时往前领先多少秒的位移
    SmoothTime = 0.18,          -- 跟随平滑时间，越小越紧
    IdleSmoothTime = 0.65,      -- 巡游时的平滑时间
    MaxSpeed = 2400,            -- 最大飞行速度（cm/s），会随玩家速度自动提高
    TeleportDistance = 1800,    -- 超过这个距离直接闪现到身边
    IdleSpeedThreshold = 25,    -- 低于这个速度算“站着”
    IdleDelay = 2.5,            -- 站多久开始绕着你飞
    IdleOrbitRadius = 95,
    IdleOrbitPeriod = 9.0,
    IdleStyle = "float",        -- float（飘在你身边轻轻浮动，默认）/ perch（站久了落到你肩上歇着；人形角色会和主角穿模）/ orbit（一直绕着你飞）
    PerchDelay = 7,             -- 站多久落肩（秒）
    -- 落地走路（只对导入的高清模型）：你在地上走或站着时，它落到你身边地上跟着走；一跑、一跳、一打架就起飞
    GroundWalk = false,         -- 实机：站在地形（草地）上时还看不见，先默认关（打开时日志有“落地走路检查”）
    GroundAhead = 180,          -- 站在你前方多远（按镜头朝向算，厘米；实机：放身后会出画面）
    GroundSide = 80,            -- 偏右多远（跟随模式是左肩时偏左）
    GroundTurnRate = 1.2,       -- 镜头转了以后，她换位置跟上的快慢
    GroundMaxSpeed = 420,       -- 你移动快过这个（厘米/秒，大约是跑起来）它就飞
    GroundLandStep = 50,        -- 它脚下的地面和你脚底高差小于这个才落地
    GroundMaxStep = 90,         -- 已经在地上时，高差超过这个才起飞（两个数分开，台阶上不会一会落一会飞）
    GroundCatchUp = 450,        -- 离你太远就先飞过来再落地
    -- GroundFootOffset = 21,   -- 模型中心到脚底的距离（厘米）。默认按模型真实的最低点自动算；脚陷进地里就填大一点，悬空填小一点
    GroundStride = 22,          -- 步长（厘米，越小迈得越碎）
    GroundBounce = 2.5,         -- 走路一颠一颠的高度
    GroundWaddle = 6,           -- 走路左右晃的角度
    GroundTrace = true,         -- 用射线找精灵脚下的地面（台阶、坡）；关掉就按你的脚底高度
    GroundTraceEvery = 0.2,     -- 多久找一次地面（秒）
    PerchSide = 24,             -- 落肩点离角色中心的横向距离
    PerchHeight = 62,           -- 落肩点相对角色中心的高度
    PerchBack = 4,              -- 落肩点往身后退多少
    PerchWingFold = -20,        -- 落肩时翅膀收拢的角度
    -- 战斗时不挡视线：飞到右上方、往远离镜头的方向躲、缩小、灯光调暗
    CombatBehavior = "hide",    -- hide（默认：一开打就飞走藏好，打完几秒飞回来）/ dodge（躲到一边，还在画面里）
    CombatReturnDelay = 3,      -- 脱战后再等几秒才飞回来（打一下停一下时不来回飞）
    CombatExtraHeight = 55,     -- 战斗时额外飞高多少
    CombatForward = 60,         -- 战斗时往远离镜头的方向挪多少
    CombatSideScale = 1.3,      -- 战斗时横向距离放大倍数
    RunScale = 0.88,            -- 跑起来时缩到多少（慢慢变）
    DashScale = 0.8,            -- 冲刺时缩到多少
    PerchFlutter = 8,           -- 落在肩上时翅膀轻扇的幅度（度），0 = 完全不动
    PerchFlutterHz = 0.7,       -- 落在肩上时轻扇的频率
    CombatScale = 1.0,          -- 战斗时缩小到多少（实玩：一打一停就忽大忽小，默认不缩）
    CombatLight = 0.35,         -- 战斗时灯光亮度比例
    CombatHoldSeconds = 4,      -- 最后一次攻击/挨打后多久算脱战
    BossBehavior = "hide",      -- 打 Boss 时：hide（藏起来，只留桌面右下角的小圆头像说话）/ follow（照常跟着）
    BossBarClasses = { "WB_BossHPBar_C" },  -- 游戏里 Boss 血条控件的类名（认 Boss 用），可以填好几个
    BossBarActorFields = { "Character", "OwnerCharacter", "BossCharacter", "TargetCharacter", "Enemy", "Boss" }, -- 血条上指向 Boss 的字段
    BossBarNameFields = { "BossName", "Text_BossName", "TXT_BossName", "BossNameText", "NameText", "Text_Name", "TXT_Name", "Name" }, -- 血条上写 Boss 名字的文字控件（读到中文名就用它，攻略本按中文名查）
    NearbyScanClasses = { "Character" },  -- 问攻略时扫附近敌人用的类（只在问的时候扫一次，不在每帧里）
    NearbyScanRadius = 8000,    -- 扫多远（厘米，8000 = 80 米。实机：精英 Boss 要走近才生成，61 米外整张图都扫不到它）
    BossDiag = true,            -- 开打却没认出 Boss 时，把屏幕上像血条的控件类名写进日志（最多每分钟一次），方便照着改上面两项
    LeaveSeconds = 0.9,         -- 打架 / 打 Boss 要藏起来时，先飞走多久（秒），0 = 直接消失
    ArriveSeconds = 0.7,        -- 打完飞回来用多久（秒），0 = 直接出现
    LeaveRise = 220,            -- 飞走时往上飞多高
    LeaveSide = 140,            -- 飞走时往肩膀那一侧飞多远
    CombatKeys = { "LEFT_MOUSE_BUTTON", "RIGHT_MOUSE_BUTTON" }, -- 按这些键就算进入战斗
    -- 任何时候：精灵离画面正中心太近（夹角小于这个度数）就往旁边让；离镜头太近就先隐身
    AvoidCenterDeg = 14,
    AvoidCenterMaxPush = 90,    -- 让开镜头中心最多推多远（厘米），只往跟随这一侧推（实测：曾被推到角色左边）
    HideNearCameraCm = 55,
    HideInCombat = false,       -- 旧配置兼容：true 等同 CombatBehavior = "hide"
    HideWhenPaused = true,
    HideInCutscene = true,
    InputLockCutsceneSeconds = 1.5, -- 视角和移动都被游戏锁住超过这么久，也当作过场动画（有的 CG 不开电影模式）
    -- 游戏人物说话时让她闭嘴（不是过场动画的对话也算）。见 dialogue.lua
    DialogueSilence = true,
    DialogueHoldSeconds = 4,    -- 最后一句对话语音开始后多少秒内都算“有人在说话”
    HideWhenNpcTalk = true,     -- 人物说话时精灵飞开（不挡画面），说完再飞回来
    NpcTalkReturnDelay = 6,     -- 最后一句对话后再等几秒才飞回来（对话中间的停顿不来回飞）
    DialogueHooks = {
        "/Script/Engine.GameplayStatics:PlayDialogue2D",
        "/Script/Engine.GameplayStatics:PlayDialogueAtLocation",
        "/Script/Engine.GameplayStatics:SpawnDialogue2D",
        "/Script/Engine.GameplayStatics:SpawnDialogueAtLocation",
        "/Script/Engine.GameplayStatics:SpawnDialogueAttached",
    },
    -- Wwise 播声音的函数。默认关：打 Boss 时游戏崩溃（UE4SS 里读 0x18），嫌疑最大的就是挂了这个——
    -- 打架时每秒几十上百个音效都要进 Lua。要试的话改成 true，先在不打架的地方试，确认不崩再说
    DialogueAkEnabled = false,
    DialogueAkHooks = {
        "/Script/AkAudio.AkGameplayStatics:PostEvent",
        "/Script/AkAudio.AkComponent:PostAkEvent",
    },
    DialogueAkPatterns = { "^vo_", "_vo_", "^vo%-", "vox", "dialog", "conversation", "subtitle", "^dlg", "_dlg" },
    DialogueAkExclude = { "attack", "hit", "pain", "grunt", "effort", "breath", "death", "jump", "dodge", "footstep" },
    DialogueDebug = false,      -- 把见到的声音事件名写进日志（最多 200 个），方便在游戏电脑上调上面的关键词（只在 DialogueAkEnabled 时有用）

    ---------------------------------------------------------------- 动画
    BobHz = 0.55, BobAmplitude = 7,
    -- 飞行姿态：按玩家水平速度（cm/s）切换。实测：走路 130~200，小跑 300~400，奔跑 500~630，闪身冲刺 2300~2800
    --   hz 扇翅频率；amp 单边摆动角度（度）；raise 翅膀整体上扬角度；down 下拍比上抬快多少（0~0.6）
    --   lift 每扇一下身体被托起多少厘米；lean 额外前倾角度；surge 奔跑时一窜一窜的前后幅度（厘米）
    Gaits = {
        hover = { from = 0,    hz = 4.2, amp = 38, raise = 0,   down = 0.15, lift = 0,   lean = 0,  surge = 0 },
        walk  = { from = 70,   hz = 3.4, amp = 46, raise = 4,   down = 0.30, lift = 2.5, lean = 4,  surge = 0 },
        run   = { from = 280,  hz = 4.6, amp = 50, raise = 6,   down = 0.45, lift = 4,   lean = 10, surge = 6 },
        dash  = { from = 900,  hz = 6.0, amp = 8,  raise = 38,  down = 0,    lift = 0,   lean = 16, surge = 0 },
    },
    GaitBlendTime = 0.2,        -- 姿态切换的过渡时间（秒）
    GaitHysteresis = 0.15,      -- 速度在两档之间来回抖时防止频繁切换（比例）
    MaxWingStepDeg = 30,        -- 翅膀一帧最多转多少度，超过会自动扇慢一点（防“抽帧感”）
    FlapAngle = 38,             -- 兼容旧配置：hover 的摆动角度
    TurnRate = 5.0, MaxLean = 18,
    MaxTurnSpeed = 300,         -- 转身最快每秒多少度
    -- 平时的朝向："follow"＝和角色看同一个方向（朝镜头侧过来一点），偶尔看一眼角色或镜头；"camera"＝一直面朝镜头（旧行为）
    IdleFace = "follow",
    IdleTurnToCamera = 50,      -- 平时最多朝镜头侧过来多少度（0＝完全背对镜头，90＝侧脸）
    GlanceEvery = 9,            -- 大约每隔几秒“看一眼”
    GlanceCameraChance = 0.2,   -- 看一眼时，看镜头的概率（其余是看角色）
    Scale = 1.0,                -- 整体缩放

    ---------------------------------------------------------------- 外观
    -- 默认用引擎基础形状拼一只发光小精灵（不依赖任何第三方模型）。
    -- 想换成游戏里现成的模型（或你自己打包的模型），把 BodyMeshOverride 填成 StaticMesh 路径，
    -- 例如 "/Game/xxx/SM_Something.SM_Something"；留空使用默认拼装外观。
    BodyMeshOverride = "",
    -- 形象：ayin（阿萤，默认）/ crane（纸鹤）/ lantern（灯笼妖）/ sword（小剑灵）/ sparrow（团雀）/ cat（小橘）
    -- 或者设置页“形象 → 导入 3D 模型”生成的名字。形象文件在 Scripts/skins 和 runtime/skins 里
    Skin = "ayin",
    BodyOverrideScale = 1.0,
    -- 高清模型：设置页导入的 3D 模型会同时存一份高清版（原模型的三角形 + 贴图）。
    -- true＝游戏里能画就用高清版，画不了自动退回小方块；false＝一直用小方块。
    -- 虚幻打包的模型（tools/ue_buddy/ 打的 pak 放进 Paks\~mods 后填）。填了就优先用它：自己的受光照材质 + 骨骼动作
    -- 也可以在 runtime/settings.txt 里写一行 "BuddyAsset<Tab>MyBuddy"（只写打包时的名字，动作自动找），改了立即重新生成
    BuddyAsset = "Aurelia",       -- 默认奥瑞莉；没装模型包就用上面的 Skin。例："Velissea" 或 "/Game/ZeroPal/MyBuddy/SK_MyBuddy.SK_MyBuddy"
    BuddyAnims = {},              -- 例：{ idle = "/Game/ZeroPal/MyBuddy/A_Idle.A_Idle", walk = "...", fly = "...", wave = "..." }
                                -- 能用的名字：idle walk fly flyfast hover perch talk，小动作 stretch look spin hop wag wave scratch doze
    BuddyScale = 1.0,             -- 精细模型的放大倍数。奥瑞莉身高 ≈ 43 厘米 × Scale × BuddyScale（设置页“模型身高”就是改它，最大 1.2 米）
    SizeBaseH = 37,             -- 人形角色的默认身高（厘米）；比它高出的部分按下面几个系数自动拉远、放低（大小可调）
    SizeSideK = 0.75,           -- 每高 1 厘米，横向多离开几厘米（1.2 米时约 170）
    SizeUpK = 0.5,              -- 每高 1 厘米，中心放低几厘米（1.2 米时 HeightOffset 约 20）
    SizeFootK = 0.5,            -- 每高 1 厘米，脚往下多放几厘米（1.2 米时约 60）
    SizeRunBackK = 0.6,         -- 跑起来时每高 1 厘米往侧后方多让几厘米（大个子不挡路）
    SizeAvoidK = 0.5,           -- 每高 1 厘米，让镜头中心多让几厘米（推开上限也跟着加两倍）
    SizeCorridorK = 0.6,        -- 镜头到角色的“通道”每高 1 厘米宽几厘米（大个子在里面就快速横着让开，不挡角色）
    SizeClearK = 0.55,          -- 每高 1 厘米，和角色身体多保持几厘米（她身子也宽了）
    BuddyYaw = 0,                 -- 模型正面和游戏前方差几度（实机：tools/ue_buddy 做的模型 0 就是正对前方）；settings.txt 里也能改
    BuddyFootOffset = 20,         -- 模型原点在脚底：从精灵中心往下挪多少厘米（大约是模型高度的一半）
    BuddyCastShadow = true,
    BuddyCopyCharRender = false,  -- 受光版试验：模型照抄主角的光照通道、自定义深度和模板值（游戏可能给主角单独打光或单独调色）。日志“渲染设置”一行看两边的值
    HumanMaterial = "unlit",    -- 人形角色（奥瑞莉）用哪种材质：unlit = 不受光（颜色准）；auto = 借游戏写实材质（受光、会偏灰）。BuddyMaterial 写了别的就以它为准
    BuddyMaterial = "auto",       -- auto：包里带了 MI_<名字>（替身母材质打包）就用它，不然运行时借角色材质；keep / char / skin / 包里材质名
    BuddyCharMaterialSkip = 0,    -- 角色材质候选跳过前几个（第一个不好看时试下一个）
    BuddyCharMaterialMatch = "",  -- 只借名字里带这几个字的材质（比如 "face"、"skin"），写了就不管默认的跳过表
    BuddyCharSource = "world",    -- world：主角和场景里别的角色身上都找（默认）；player：只找主角
    BuddyCharVector = "",         -- 改借来材质的颜色参数，例："SkinTint=1,1,1,1"
    BuddyCharScalar = "",         -- 改借来材质的数值参数，例："ColorTiling=1; NormalTiling=1"（衣服材质会把贴图平铺几十倍）
    BuddyCharTexture = "auto",    -- auto（默认）：先用包里的虚拟贴图版 T_<名字>_VT，再普通版，最后 png；pak：只用包里普通版；raw / lit：png；也可写皮肤文件夹里的 png 名
    BuddyCharFill = "",           -- 把借来材质的其它贴图换成纯色，去掉主角衣服的布纹，例："Mix=1,0.5,0,1; MaskTex=0,0,0,0"
    BuddyCharNeutral = true,      -- 借来的角色材质里残留的主角贴图（Mix、SCMT_Map、细节图）换成中性纯色，不然按我们的 UV 印成绿斑
    BuddyCharDry = true,          -- 关掉游戏角色材质默认的六成雨水湿润（Wetness Min/Max、雨滴两项设 0）
    BuddyAnimMode = "bones",      -- bones：Lua 每帧转骨头（默认）；anim：放包里的动作资源（实机会崩，别用）
    PoseForce = "",             -- 排查用：一直摆某个关键姿势（hover flyfast talk stand wave stretch scratch doze，rest＝静止姿势）；settings.txt 里也能改
    PoseBlend = 0.9,            -- 人形角色（有 pose_<名字>.lua 关键姿势表）换姿势用几秒平滑过去（0.45 太快像机器人）
    HumanSwayScale = 0.5,       -- 人形角色整体摇摆是小动物模型的几倍（动作要轻、要柔）
    HumanHairSway = 8,          -- 人形角色双马尾左右轻摆的角度（度）
    PoseHold = 0.6,             -- 按状态选的姿势要稳定这么多秒才换（不来回切）
    PoseFlyBlend = 1.4,         -- 进出飞行姿势（起飞、落地）用几秒过去（脚嗖一下就抬上去，要慢一点）
    PoseLegLag = 0.35,          -- 换姿势时腿比身子晚多少（0~0.8，比例）：身子先倾、腿再跟上，像有前摇后摇
    HumanFlyEnter = 150,        -- 人形角色自己的速度过这么多（厘米/秒）才换飞行姿势（主角站稳了她还翘着脚在飞）
    HumanFlyExit = 120,         -- 降到这么多以下就回漂浮姿势（实测：90 太低，停下后腿收得晚）
    HumanLandStill = 0.6,       -- 角色站定这么多秒后，她一定收腿落停，不管自己还在飘多快（停下后还翘着脚，老问题）
    HumanLandLag = 120,         -- 前提：她离自己该在的位置不到这么多厘米（离得远、正在追就照常飞）
    Rotor = 1,                  -- 头顶小螺旋桨转不转（模型里有 rotor 骨头才有，比如 yolumo）；0 = 不转
    RotorHz = 2.5,              -- 悬停时每秒转几圈
    RotorFastHz = 6,            -- 快飞时每秒转几圈（太快在屏幕上会像倒着转，别超过 8）
    RotorDozeHz = 0.8,          -- 打瞌睡时
    RotorTau = 0.6,             -- 转速跟上的快慢（秒），越大惯性越大
    RotorAxis = "Y",            -- 绕骨头哪根轴转（导进虚幻后骨头方向一般是 Y）
    DozeFx = 1,                 -- 打瞌睡时鼻涕泡和头顶 Zzz（模型里有 bubble、z1~z3 骨头才有，比如 yolumo）；0 = 不要
    DozeAfter = 40,             -- 有这些道具的模型：平静多少秒以后才会打瞌睡
    DozeDur = 7,                -- 一次打瞌睡多少秒（最后惊醒、泡泡破掉）
    BubbleHz = 0.45,            -- 鼻涕泡一呼一吸的快慢（每秒几次）
    ZzzYawSign = 1,             -- Z 转向镜头的方向；实机看到 Z 背对镜头（反着的）就改成 -1
    HairWind = 1,               -- 人形角色飞起来时双马尾迎风扬起、快速摆；0 = 关
    HairWindMul = 1.8,          -- 扬起多少（快飞姿势里的扬起角度的倍数，1.8 ≈ 满速时再往后上扬 35° 左右）
    HairFlapHz = 2.4,           -- 满速时摆动快多少（赫兹，加在静风的 0.2 上）
    HairFlapDeg = 6,            -- 满速时摆动幅度（度，越往发梢越大）
    HairSpringHz = 1.1,         -- 头发跟风的快慢（越大跟得越快）
    HairSpringDamp = 0.3,       -- 头发的阻尼（越小停下时甩得越多）
    SkirtWind = 1,              -- 飞起来时裙摆也迎风：后片兜风往外掀、前片贴腿，叠一层拍打；0 = 关（每帧少调一次引擎）
    SkirtWindDeg = 16,          -- 满速时后片往外掀几度（前片往里收约三分之一）
    SkirtFlapDeg = 5,           -- 满速时裙摆拍打幅度（度，后缘最大）
    SkirtWindMaxDeg = 22,       -- 掀起加拍打合起来的上限（度），防穿模、防掀太高
    HumanBlink = 1,             -- 人形角色眨眼（模型里有 eye.L / eye.R 骨头才会；0 = 关）。不会眨眼有点愣
    BlinkEvery = 4,             -- 平均几秒眨一次（每次在 0.5～1.5 倍之间随机，偶尔连眨两下）
    BlinkTime = 0.16,           -- 一次眨眼多久（秒，半闭 → 闭 → 半闭 → 睁）
    BlinkTalkMul = 0.6,         -- 说话时眨眼间隔乘这个（越小眨得越勤）；开口、转头看人时也会眨一下
    BlinkClosed = 0.1,          -- 闭眼时眼睛压扁到原来的多少（姿势表 pose_<名字>.lua 里写了 blinkClosed 的模型用它自己的，比如 yolumo 0.02）
    BlinkAxis = "Y",            -- 沿哪根轴压扁（X / Y / Z / all）。骨头朝上，Blender 里是 Y；游戏里要是压错方向就换一个试
    HumanFlowPerFrame = 14,     -- 人形角色飘荡：马尾每帧都设（6 根）；裙摆、刘海、嘴按“偏了多少”设，这里是它们每帧最多几根（0 = 关飘荡）。
                                -- 平时平均每帧只设 4～6 根（不动就不设），起步急停那一下才用满；少于 12 时快飞起步会看出卡顿
    HumanFlowStepDeg = 0.3,
    -- 在写实的游戏里像洋娃娃。真人从不完全静止，也不会按正弦慢慢摇头：
    HumanAttention = 1,         -- 注意力：头看着一处停 1.5～4 秒，再很快（0.2～0.4 秒）转向下一处；约 2 成是往旁边看一眼再转回来（0 = 关）
    HumanAttnYaw = 6,           -- 平时换注视点时头左右最多偏几度（往旁边看一眼是 10～16°）
    HumanAttnAway = 0.2,        -- 换注视点时“往旁边看一眼”的机会
    HumanHeadIdleScale = 0.3,   -- 开了注意力以后，原来那种正弦慢摇头留几成
    HumanGaze = 1,              -- 视线（v4.0 B2 起虹膜是单独一层的模型）：换注视点时眼睛先到、头后到，头停着时眼睛偶尔小小地挪一下（倍数，0 = 不动）
    HumanHeadScale = 1,         -- 头整体缩放再乘几（姿势表里这个模型自己的 headScale 之上；薇莉瑟 玩家要缩 5%，写在姿势表里）
    HumanNodDeg = 5,            -- 说话带开心、得意这类情绪时轻轻点一下头（度）；人形角色不再原地蹦一下（开口时“噔”一下）
    HumanBreathDeg = 1,         -- 呼吸：胸口一起一伏的角度（度），约 4 秒一次；0 = 不呼吸
    HumanBodyBreath = 0,        -- 整个模型一胀一缩的呼吸（小动物模型用的 HDBreath），人形角色默认关（像充气娃娃）     -- 裙摆、刘海想要的朝向偏过几度才重设一次（越小越顺、调用越多）
    HumanBangs = 1,             -- 刘海、鬓发短骨头轻轻飘（0 = 不动；模型绑了 bang 骨头才有；和头发飘荡按根数分名额，不多调引擎）
    HumanBangAmp = 1,           -- 刘海、鬓发飘动幅度（倍数）
    HumanBangSign = 1,          -- 往前飘的方向，实机看到往脸上贴就改成 -1
    HumanMouth = 1,             -- 说话时张嘴（0 = 不张；模型有口腔片、绑了 mouth 骨头才有，v3.7 起的薇莉瑟）
    HumanMouthAmp = 1,          -- 张嘴幅度（倍数，1 = 全开约 15 毫米；嫌夸张调 0.6）
    SkirtSwayDeg = 3,           -- 裙子整条像钟摆一样慢慢左右、前后荡的角度（度；0 = 不荡，只有原来的一圈小波浪）
    HairWaveLag = 0.15,         -- 双马尾每节比上一节慢多少（弧度）。大了整条扭成 S 形像触手（原来 0.9），小了整条一起荡
    HairWindMax = 0.35,         -- 快飞迎风时双马尾在快飞姿势上最多再往后扬多少（快飞比站着多扬的角度的倍数；原来不封顶，马尾翻到水平像两根角）
    HairInertia = 1,            -- 双马尾跟着身体动作甩：头转、东张西望时慢半拍跟过去，转身时往后拖，起步/急停时前后甩（倍数，0 = 关）
    HairInertiaHz = 1.3,        -- 甩动的快慢（赫兹，越大跟得越紧）
    HairInertiaDamp = 0.3,      -- 甩动的阻尼（越小停下后晃得越久，1 = 不晃）
    HumanTalkPose = 0,          -- 1 = 说话时摆说话姿势（抬右手）。不要，说话时保持漂浮
    HumanTalkGesture = 1,       -- 1 = 停着说话时比划几下小手势：先伸右手、再伸左手、再两手，每个做完放下歇一会儿（两只手一直支棱着像个呆子；又说抬起来做几个动作就行，别一直举着）。0 = 不比划
    HumanGestureEvery = 1.4,    -- 每个说话手势摆多少秒
    HumanGestureRest = 1.4,     -- 做完一个手势放下歇多少秒再做下一个
    HumanGestureMax = 3,        -- 一句话最多比划几下，之后放着不动
    PoseSkipSame = 0,           -- 1 = 切换姿势时跳过“没变”的骨头（省调用）。实机：跳过后有一只胳膊没放回站姿（父骨头动了，子骨头跟着歪），默认全设
    PoseDebug = 0,              -- 1 = 姿势切换完读回手臂骨头的实际朝向写日志（排查左右手不一样用）
    HumanIdleActs = { "look" }, -- 人形角色站着时做哪些小动作（HumanActPoses=0 时）；{} = 都不做
    HumanActPoses = 0,          -- 1 = 挥手、伸懒腰、挠头时摆抬手姿势。默认不摆，只保留一个待机漂浮姿势
    HumanFloatLayer = 1,        -- 分层漂浮（参考开源“数字生命”量的数字）：慢层随机飘 + 快层身体起伏，手反着、腿慢半拍；0 = 旧的
    HumanFloatSide = 0.10,      -- 慢层左右飘多少（身高的比例）
    HumanFloatUp = 0.07,        -- 慢层上下飘多少（身高的比例）
    HumanFastBob = 0.03,        -- 快层身体起伏（身高的比例）
    HumanFastBobHz = 0.77,      -- 快层频率（约 1.3 秒一次）
    HumanAnchorStill = 1,       -- 人形角色：角色站着原地转镜头时，她留在原地不跟着绕（0 = 和小精灵一样跟镜头）
    AnchorTurnRate = 2.5,
    HumanAvoidUpScale = 0.3,
    HumanAccelLean = 0.012,     -- 人形角色：前倾里按加速度加的部分（起步往前冲、停下往后仰的“前摇后摇”）
    HumanAccelLeanMul = 1.6,    -- 加上加速度后，前倾最多是 MaxLean 的几倍
    HumanLeanHz = 1.1,          -- 前倾弹簧的快慢（次/秒）
    HumanLeanDamp = 0.4,        -- 弹簧阻尼：小于 1 时停下会多仰一点再回正，越小晃得越多    -- 人形角色挡镜头中线时，往上下让的比例（1 = 和小精灵一样；小了就主要往旁边让）
    LeadSmoothRate = 4,         -- 移动时领先量用的速度平滑快慢（越小越稳，角色步子的快慢起伏不会让精灵一顿一顿）
    FlyZLeadDead = 60,          -- 上下速度小于这个（厘米/秒）就不提前追高度，平路的小起伏不跟       -- 上面开着时，角色走起来后她转回镜头那一侧的快慢
    HumanGlanceBody = 15,       -- 人形角色“看一眼”角色或镜头时，上身最多转几度
    HumanGlanceHead = 30,       -- 剩下的由头转，最多几度（再多就不看了）
    HumanIdleTurnToCamera = 120, -- 人形角色平时从角色朝向往镜头侧过来几度（50 时镜头里一直是后背；180 = 正对镜头）
    HumanBubbleUp = 0.56,       -- 人形角色说话气泡底边高度 = 身高（43 厘米 × BuddyScale）× 这个倍数 + HumanBubbleOffset
    HumanBubbleOffset = -2,     -- 见上（厘米）。实测身高 43 时抬 22 厘米、身高 90 时抬 48 厘米正合适
    HumanTalkTurn = 20,         -- 人形角色说话时身体往角色转几度（剩下的由头补），不再整个人侧过去
    TalkWhileMovingFaceFwd = 1, -- 往前飞的时候说话：身体朝前不转向角色（走路时朝前优先）；0 = 照旧转向角色
    TalkMoveHead = 15,          -- 那时头最多往角色那边偏多少度
    HumanYawDrift = 4,          -- 慢慢左右转身的角度
    HumanLayerSwayScale = 0.25, -- 分层漂浮时整体左右摇摆再收小
    HumanFlowAmp = 1.0,         -- 头发、裙摆飘荡幅度的倍数
    FollowDebug = 0,            -- 排查跟随位置：1 = 每 0.2 秒把角色、目标点、她的相对位置写进日志（多一次引擎调用，平时别开）
    -- 生成模型时改材质标量参数（下划线当空格，分号隔开；写空值关掉）；BuddyMatFade = 数 等于 "Fade=数"
    -- 实测：粗糙度下限 0.85 时竹林里身上的绿色反光少一点、看着更实（1 会让头发发闷）
    BuddyMatScalars = "",         -- 运行时改材质数值参数，比如 "Roughness_Min=0.85"；@槽名 只改那个槽（"Roughness_Min@Cloth=1"）。起默认空：分材质槽的包已经在打包时设好
    -- BuddyMaterial = "unlit" 时（试验）：借游戏里不受光的特效母材质，颜色不被光照压淡
    BuddyUnlitParent = "/PBZVFXPack/VFX/A_Materials/Template/Original/M_FX_ClipMaster_001.M_FX_ClipMaster_001",
    BuddyUnlitTexParam = "MainTex",   -- 母材质里贴图参数的名字
    BuddyUnlitScalars = "",           -- 额外标量参数 "名=值;…"（参数名原样写，带下划线）
    BuddyBrightness = 1,          -- 设置页“模型亮度”（0.4～1.2），改了马上重新生成
    BuddyUnlitTexture = "",       -- 不受光版的贴图从哪个包拿（包名，比如 AureliaR52M；空 = 模型自己的包）
    BuddyContrast = 1,            -- 设置页“对比度”（0.7～1.5），乘到不受光材质的 Tex_Color_Pow 上（对比、饱和一起升，中间调略暗）
    BuddySaturation = 0.7,        -- 设置页“饱和度”：在 BuddyUnlitSatLevels 里挑最近的一档贴图（0.7 = 70 档C）
    BuddyUnlitSatSet = "",        -- 分档贴图的包名前缀（比如 AureliaR53S，包名 AureliaR53S80…）；空 = 不分档，用 BuddyUnlitTexture
    BuddyUnlitSatLevels = "",     -- 有哪几档（百分数，比如 "60,70,80,90,100"）
    BuddyUnlitBrightness = 0.7,       -- 不受光版的亮度（1 = 贴图原色；1 太亮，实测选 0.7）。换算成 Tex_Color_Pow = 1 + (1 - 亮度) × 1.5
    -- 每个模型自己的贴图设置（按 BuddyAsset 的名字；管分档贴图、不受光亮度、用哪种材质和受光版各槽颜色，切模型时自动换，压过 settings.txt，见 uebuddy.lookCfg）
    BuddyLooks = {
        -- 薇莉瑟用包里自带的受光材质。分槽调色：皮肤变暖不发灰，头发、白衬衫暗一档，靴子红得沉，和竹林最融合（R 饱和度、G 亮度、B 对比度）
        Velissea = { HumanMaterial = "keep",
            BuddyMatVectors = "Albedo_Controls@Skin=1.45,0.68,1.05,0;Albedo_Controls@SkinBody=1.3,0.7,1.05,0;Albedo_Controls@Hair=0.95,0.8,1.05,0;Albedo_Controls@Cloth=0.85,0.85,1.05,0;Albedo_Controls@Metal=1,0.9,1,0" },
        -- Yolumo 和奥瑞莉用不受光材质，颜色准（受光材质会让它们发灰）
        Yolumo = { HumanMaterial = "unlit", BuddyMaterial = "auto" },
        Aurelia = { HumanMaterial = "unlit", BuddyMaterial = "auto" },
    },
    BuddyUnlitVectors = "",           -- 额外颜色参数 "名=R,G,B,A;…"（A 是遮罩，要写 1）
    BuddyMatVectors = "",         -- 运行时改材质颜色参数，比如 "Albedo_Controls=1.2,0.8,1.3,0"（R 饱和度、G 亮度、B 对比度）；空 = 用打包时的
    BuddyMatProbe = 0,            -- 排查材质发虚：1 = 生成模型时把材质父链、混合模式、所有参数写进日志（只读，只做一次）
    HumanFlowDebug = 0,         -- 排查双马尾：1 = 每 0.1 秒把两边发梢的朝向、当前姿势、速度、风写进日志（多几次引擎调用，平时别开）
    HumanBobScale = 0.35,       -- 人形角色整体上下飘的幅度比例（停着时晃荡太大）
    HumanLeanScale = 0.35,      -- 人形角色飞行时整体前倾、侧倾按这个比例收小（快飞姿势本身已经前倾）
    BuddyAnimate = true,          -- false：只摆模型不放动作（排查用）。这两个也能在 settings.txt 里改
    HDModel = true,
    HDDoubleSided = true,       -- 正反两面都画（防止模型朝向约定不同时看起来是空的）
    HDAnimate = true,           -- 高清模型整体动：呼吸、上下浮动、左右摇摆，说话时一缩一缩（它没有能单独扇的翅膀）
    HDBreath = 0.03,            -- 呼吸缩放 ±3%
    HDBob = 4,                  -- 上下浮动 ±4cm
    HDSwayDeg = 8,              -- 左右摇摆 ±8 度（飞得快时再大一点）
    HDParts = true,             -- 拆块动：模型在 Blender 里拆成头、手、翅膀、裙摆、尾巴等几块并命名的，每块单独摆动
    HDMaxParts = 6,             -- 最多几块单独动（多了每帧引擎调用变多；部件多时隔一帧动一半）
    HDPartAmp = 1.0,            -- 部件摆动幅度倍数
    HDIdleActs = true,          -- 待机小动作：平静时每隔一阵做一个（伸懒腰、东张西望、转圈、蹦一下、甩尾巴、挥手、挠头、打瞌睡）
    HDActMin = 9,               -- 两个小动作之间最少隔几秒
    HDActMax = 20,              -- 最多隔几秒
    -- HDActs = { "look", "hop" },  -- 只想要其中几个就取消注释，填动作代号
    HDWingFlap = 0.9,           -- 翅膀部件跟着扇翅角度扇多少
    HDRoughness = 0.85,         -- 受光照材质的粗糙度（越大越哑光、越不发白）
    HDSpecular = 0.2,
    HDTextureSRGB = true,       -- 贴图按 sRGB 颜色读（颜色发白时就是这个不对）；"keep"＝不改游戏读进来的设置
    HDLightScale = 0.15,        -- 用高清模型时，精灵自带的点光调到多少（太亮会把模型照白；0＝不要自带光）
    HDLightColor = { R = 255, G = 250, B = 240 },   -- 用高清模型时自带点光的颜色（白光，不把模型染橙）
    HDPreferLit = true,         -- 优先用受光照的材质（有明暗，不发白）；找不到才用不受光照的
    HDScanGameMaterials = true, -- 在游戏自己已加载的材质里找一个能贴底色贴图的受光照材质
    HDMaterial = "unlit",       -- 贴图用的材质：unlit＝不受光照（默认；明暗导入时已烘进贴图，颜色最稳）；
                                -- auto＝在游戏的材质实例里找受光照、真用底色贴图的（实机：只找到 HLOD 材质，颜色不稳，先不默认）；
                                -- 也可以填材质路径，配合 HDMaterialParam
    HDAllowHLOD = false,        -- auto 时也用 HLOD（远处简化模型）的材质：实机颜色不稳、贴着地形会被吃掉，默认不用
    HDMaterialSkip = 0,         -- auto 找到的候选材质跳过前几个（实机上第一个效果不好时，改成 1、2 试下一个）
    HDGuessParams = false,      -- 按常见参数名猜游戏母材质（实机猜中 BasePBR 却整只纯白，默认不猜）
    HDLitSwapRB = true,         -- 受光照材质用红蓝对调的原色贴图（实机三种 HLOD 材质都是对调后最接近原色）；
                                -- 颜色不对就试 false 或 "auto"（按材质名猜）。日志“红蓝对调 是/否”
    HDBoundsScale = 1,          -- 高清模型的包围盒放大几倍（实机：落地看不见原来是陷进地里，不是被剔除，保持 1）
    HDCastShadow = true,        -- 高清模型投影子（和场景在同一个世界里的关键）
    HDLightScaleLit = 0,        -- 用上受光照材质时自带点光的倍数（0＝不要，交给场景的光）
    -- 颜色（0~1）。陪伴程序换角色时会通过指令覆盖。
    BodyColor = { R = 1.00, G = 0.86, B = 0.55 },
    WingColor = { R = 0.55, G = 0.92, B = 1.00 },
    AccentColor = { R = 1.00, G = 0.45, B = 0.55 },
    HairColor = { R = 0.10, G = 0.16, B = 0.26 },
    LightColor = { R = 255, G = 214, B = 140 },
    LightIntensity = 900,       -- 点光源亮度，0 = 不发光
    LightRadius = 260,
    -- 可选：挂一个游戏自带的 Niagara 特效当拖尾（填 NiagaraSystem 路径，留空不挂）
    TrailNiagara = "",

    ---------------------------------------------------------------- 字幕气泡
    ShowBubble = true,
    BubbleFontSize = 20,
    BubbleMaxCharsPerLine = 18,
    BubbleSideGap = 70,         -- 头顶放不下气泡时（近景、长句），气泡贴屏幕顶、挪到精灵旁边，离精灵多远
    BubbleScreenW = 0,          -- 气泡靠边被切时手动填真实屏幕宽（像素，比如 2560）；0 = 自动量
    BubbleMinSeconds = 2.5,
    ShowNameTag = false,        -- 头顶显示名字。默认不显示，想要就改成 true 重启游戏
    NameTag = "奥瑞莉",

    ---------------------------------------------------------------- 与陪伴程序通信
    BridgeEnabled = true,
    StateIntervalMs = 400,      -- 游戏状态写出间隔
    InboxIntervalMs = 80,       -- 读取指令间隔
    LowHpRatio = 0.30,          -- 和游戏自己的低血心跳声差不多同时提醒
    BigHitRatio = 0.22,         -- 单次掉血超过最大血量的这个比例 = “被打懵了”
    IdleChatSeconds = 15,       -- 站着不动多久开始搭话（录视频要她多说话，别干等）
    IdleChatStages = { 15, 60, 180 },  -- 站着不动时这几个时间点各说一次：搭话 → 催你干正事 → 等你回来

    ---------------------------------------------------------------- 整活提醒（摔、卡墙、绕圈、喝药、体力）
    AnticsEnabled = true,
    CriticalHpRatio = 0.10,     -- 血低于这个比例 = 快没了，马上喊“快跑/快喝药”
    HealNagSeconds = 5,         -- 残血超过这么多秒还没回血 → 催你喝药
    HealJumpRatio = 0.15,       -- 一下子回了这么多血 = 喝药了（八成血以上还喝 = 浪费，会被吐槽）
    HealWindowSeconds = 5,      -- 几秒内累计回够上面这么多血才算喝药（游戏里喝药是慢慢涨上去的；慢慢自然回血不算）
    HealGapSeconds = 1.0,       -- 回血中间停顿不超过这么久，算同一口药
    WastedHealMinGain = 0.05,   -- 八成血以上喝药、回到满血：涨了这么多就算“浪费药”（满血再喝涨不了血，看不出来）
    HealEventGap = 8,           -- 两次“喝药”事件至少隔几秒（以前 25 秒，连喝几口只算一口）
    FallHeight = 1200,          -- 掉下去超过 12 米算“摔了”（单位厘米）
    StuckSeconds = 4,           -- 推着摇杆却原地不动这么久 = 撞墙了
    StuckGapSeconds = 150,
    WanderWindowSeconds = 150,  -- 这么长时间里（不打架）……
    WanderPathCm = 6000,        -- ……跑了 60 米以上……
    WanderNetCm = 1500,         -- ……结果离起点不到 15 米 = 在绕圈，像迷路
    WanderGapSeconds = 420,
    -- 体力属性名：游戏里没确认过。读不到时会在属性集里自动找名字带 Stamina / Endurance 的；
    -- 都找不到就自动关掉。Ctrl+Shift+F10 诊断会把全部属性名列进日志，照着填。
    -- 喝药检测：挂游戏“用药”的函数（满血喝药血量不变，光看血量认不出来）。名字来自实机 UE4SS 对象转储
    MedicineHook = true,
    MedicineHooks = { "/Script/ProjectPBZ.PBZBackPackSubsystem:UseMedicine" },
    MedicineIgnore = {},        -- 药名里带这些词的不算喝药（日志“喝药：xxx”会列出每种药的名字，发现是加攻击这类功能药再填）
    MedicineDedupSeconds = 1.5, -- 一口药可能连着报两次，这么近的只算一次
    StaminaAttr = "Stamina",
    MaxStaminaAttr = "MaxStamina",
    LowStaminaRatio = 0.12,

    ---------------------------------------------------------------- 快捷键（UE4SS 键名）
    KeyToggle = "F10",          -- 显示/隐藏
    KeyDiagnostics = "F10",     -- 配合 Ctrl+Shift：写诊断日志

    UpdateEveryFrame = true,    -- 跟着游戏每一帧刷新（推荐）；旧版 UE4SS 不支持时自动改用 UpdateMs
    UpdateMs = 16,              -- 备用：按毫秒刷新的间隔
    Debug = false,
}
