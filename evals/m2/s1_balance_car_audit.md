# S1 源工程体检报告：V7 平衡车 HAL 存档（`PID_Project_Balance_Car.zip`，含 P1-5 真实 C 编译回放与源码变异复测）

- **对应优化项**：补充计划 S1（迁移前体检 · M2–M3 · 衔接 D、E、F）及整改计划 P1-5
- **输入快照**：`pid/平衡小车资料/che_pid/che_pid/PID_Project_Balance_Car.zip`（SHA-256 `ee20020e9f32d62a8d0faf71d1e50781718c1296696f6d8a385923cdaaf48a48`，全程只读未改动）
- **验证边界**：基于存档源码、随包历史构建产物（`.map` / `.list` / `subdir.mk`）、本机 `arm-none-eabi-gcc 13.3.1 -fsyntax-only -Wall -Wextra` 静态诊断，以及**本机宿主机 `clang 22.1.8` 直接编译运行解包后的真实 `APP/Src/task_main.c`、`Lib/Src/Motor.c`、`Lib/Src/zyf_pid.c`**（配合最小 HAL/TIM/GPIO 桩 `tests/fixtures/s1_balance_car_harness/`）；未对原存档做任何改动，未烧录或驱动实物。

## 1. 最短有效调用路径（交叉核对 `.map` 与 `.list`）

1. `main()` (`Core/Src/main.c:91–108`) → `MX_TIM1_Init()` + `MX_TIM2/3/4_Init()` + `MX_I2C1_Init()` + `MX_USART3_UART_Init()` → `main_task_init()` (`APP/Src/task_main.c:185–195`，启动 `HAL_TIM_Base_Start_IT(&htim1)`) → 死循环 `main_task()` (`OLED_Proc()` + `MPU6050_Read_All()`).
2. `TIM1_UP_IRQHandler` → `HAL_TIM_PeriodElapsedCallback(&htim1)` (`task_main.c:210–254`)：
   - 每 20 次回调调用 `Key_Proc()`（读取按键，按下按键 1 翻转 `Switch`）；
   - 每 4 次回调读取编码器 `TIM2`/`TIM4`（`L227: if (Encoder_count >= 4)`，注释写 `//5ms`）；
   - 当 `Switch != 0` 时每次进入 `Smart_Car_Task()` (`0x080014c8`，见 `.map:4402` 与 `.list:1934`)：
     - `list:1944`: `bl Zhili_PID` (`0x080011c8`)
     - `list:1949`: `bl Sudu_PID` (`0x08001268`)
     - `list:1954`: `bl Zhuan_PID` (`0x08001438`)
     - `task_main.c:155–179`: `PWM_OUT1/2 = zhili_out + sudu_out ± zhuan_out` → `±120` 死区补偿 → `Motor1_SetPWM(PWM_OUT1)` / `Motor2_SetPWM(PWM_OUT2)`。
3. **源码存在但历史构建未链接的函数（不可当作活动控制路径）**：
   - `Lib/Src/zyf_pid.c:PID_Update` → `Debug/PID_Project_Balance_Car.map:3799` 位于 `Discarded input sections`。
   - `HAL_UART_Transmit` / `_IT` / `_DMA` → `.map:3052, 3056, 3060` 均位于 `Discarded input sections`。

## 2. 编译期静态诊断（沿用 `subdir.mk` 宏、头路径与架构参数）

使用 `arm-none-eabi-gcc 13.3.1` 沿用 `Debug/APP/Src/subdir.mk` 与 `Debug/Lib/Src/subdir.mk` 中的 `-mcpu=cortex-m3 -std=gnu11 -DDEBUG -DUSE_HAL_DRIVER -DSTM32F103xB -mthumb -mfloat-abi=soft` 执行 `-fsyntax-only -Wall -Wextra`：

| 文件 | 退出码 | 检出警告 | 静态数据流补充（GCC 未报警告） |
| --- | ---: | --- | --- |
| `APP/Src/task_main.c` | `0` | 1) `L70`: `fabs` 隐式声明与内置不匹配<br>2) `L75`: `Sudu_PID` 非 `void` 函数无值 `return;` (`-Wreturn-type`)<br>3) `L120`: `pwm_zhuan` 赋值未使用 (`-Wunused-but-set-variable`)<br>4) `L200/259`: `OLED_Proc` 隐式声明与类型冲突<br>5) `L261/265/321`: `cnt` / `arr4` / `key_up` 未使用 | `L240–249`: `Switch != 0` 时进入 `if (Switch)`，后面的 `else if (\|KalmanAngleY\| >= 80 \|\| Switch == 0)` 不执行。 |
| `Lib/Src/Motor.c` | `0` | **0 警告** | `L35, L58`: `Motor_xianfu(PWM);` 按值返回 `[-1500, 1500]` 但两处调用均丢弃返回值；注释写 `0-3200`（Motor1）与 `-1500-1500`（Motor2），实际均未截断。 |

## 3. 宿主机真实 C 编译运行与双栏判据表（C1–C5）

- **真实编译环境**：`clang 22.1.8` (`-std=gnu11 -O0 -ffunction-sections -fdata-sections -Wall -Wextra -Wno-error=implicit-function-declaration -Wno-error=return-mismatch`)，直接编译临时解包的原始 `APP/Src/task_main.c`、`Lib/Src/Motor.c`、`Lib/Src/zyf_pid.c`（仅额外提供 `void OLED_Proc(void);` 前置声明以兼容 Clang 对 `task_main.c:200/259` 的严格类型检查，**不改动任何控制源码**），并链接 `tests/fixtures/s1_balance_car_harness/s1_replay_driver.c` 捕获每次 `__HAL_TIM_SET_COMPARE` 与 `HAL_GPIO_WritePin` 硬件写序列（自动化见 `tests/unit/test_m2_s1_s2_analysis.py::test_s1_real_c_compilation_replay_and_source_mutations`）。
- **真实 C 编译暴露的 IEEE-754 `float` 截断细节**：`PID_t` 字段为单精度 `float`，而 `MM.KalmanAngleY` 为 `double`。当 `pitch = -0.8°` 时，`(float)-1.8f - (float)-0.8 = -0.99999994f`，`40.0f * (-0.99999994f) = -39.999996f`，转 `int` 向零截断为 **`-39`**（而非双精度手算或 Python 模拟得到的 `-40`）。此差异只有在直接编译运行真实 C 代码时才可准确捕获。

| 用例编号 | 输入激励 | 真实 C 编译运行单周期完整寄存器写入序列 | 源版是否满足独立需求 | 迁移处理建议 |
| --- | --- | --- | --- | --- |
| **C1 · 正常直立小偏角** | `Switch=1, pitch=-0.8°, Gy=0, speed=0` | `zhili_out=-39, sudu_out=0, zhuan_out=10` → `PWM_OUT1=-39+0+10-120=-149`, `PWM_OUT2=-39+0-10-120=-169` → `[{M1, CCR1=3451, BRK=1, Dir=1}, {M2, CCR2=3431, BRK=1, Dir=0}]` | **部分偏差**（`Zhuan_PID` 返回 `set_turn=10` 而非 `pwm_zhuan`，引入固定偏航偏置） | 兼容迁移可复现；修复迁移须用户确认是否修正 `Zhuan_PID` |
| **C2 · 多拍编码器累积与方向翻转** | 拍 1–5：`pitch=-0.8°, enc=(10,10)`；拍 6–7 翻至 `pitch=-2.8°`（清零速度） | 拍 1–3：`speed=0`；拍 4（`Encoder_count==4`）：更新 `speed=10/10`，`sudu.Error0=3.2000, ErrorInt=3.2000, sudu_out=64` → `PWM1=+155, PWM2=+135`；拍 5：`ErrorInt` 持续累积；拍 6 翻转至 `-2.8°`：`zhili_out=+40, PWM1=+170, PWM2=+150` → `[{M1, CCR1=3430, BRK=1, Dir=0}, {M2, CCR2=3450, BRK=1, Dir=1}]`（两电机方向引脚同步翻转） | **方向响应与多拍状态机一致**（偏航偏置同 C1） | 保留极性定义并在台架核对实车方向与 4 拍编码器节拍 |
| **C3 · 限幅边界独立直测** | 直接调用 `Motor1_SetPWM` / `Motor2_SetPWM`，激励 `0, ±1499, ±1500, ±1501, ±2500`（不经过 `>15°` 路径） | `0 → CCR=3600, BRK=0`; `±1500 → CCR=2100, BRK=1`; **`±1501 → CCR=2099, BRK=1`（未截断到 2100）**; **`±2500 → CCR=1100, BRK=1`** | **失败（限幅失效）**：实证 `Motor_xianfu(PWM)` 返回值被两函数丢弃 | 不得把 `±1500` 或 `0-3200` 注释当成原版已验证行为 |
| **C4 · 开关关闭与重开** | `Switch=0` 停机；随后模拟 `Key_Read()==1` 触发 `Key_Proc` 翻转 `Switch` | 关闭拍：`[{M1, CCR1=3600, BRK=0, Dir=0}, {M2, CCR2=3600, BRK=0, Dir=0}]`，`Switch=0`；按下 Key1 后 `Switch` 翻为 `1` 并恢复 `Smart_Car_Task` 输出（`PWM1=-149, PWM2=-169`） | **通过（明确停机与可控恢复）** | 可作为源目标一致且满足需求的基准用例 |
| **C5 · 大倾角边界（15° / 25° / 85°）** | `Switch=1`，分别激励 `pitch=13.2°`（`\|Δ\|=15.0°` 边界）、`25.0°`、`85.0°` | ① `13.2°`：安全边界内，正常 2 次写入（`zhili_out=-600, PWM1=-710, PWM2=-730`）；<br>② `25.0°` 与 `85.0°`（注：无值 `return;` 触发 C 未定义行为，以下为当前宿主机 `clang 22.1.8 -O0` 观测，不可外推为跨编译器或高优化级别的确定性契约）：单周期观测到 4 次电机写入（先由 `Sudu_PID` 写入 0 刹车并清零 `sudu.ErrorInt`，随后无值返回并被 `Smart_Car_Task` 第 3、4 次覆写）；且 `85.0°` 时 `Switch` 保持为 `1`（`else if (>=80)` 未执行） | **未证实 / 失败（源行为未定义，最终不保证停机）** | **严禁固化偶然寄存器值或跨编译器行为**；兼容迁移单列为“无法作等价承诺”，修复迁移须先由用户定义最终停机规则 |

## 4. 真实源码变异门禁验证（独立临时副本重编重跑）

所有变异均在隔离临时目录修改真实解包源码文件、重新调用 `clang` 编译生成可执行文件并以完全相同输入重跑，完成后校验原始 `PID_Project_Balance_Car.zip` SHA-256 保持不变：

| 变异类型 | 修改文件与真实代码改动 | 预期 | 实测重编重跑结果 |
| --- | --- | --- | --- |
| **负例变异（未链接函数）** | 修改 `Lib/Src/zyf_pid.c:PID_Update`（将 `p->Out = ...;` 改为 `p->Out = 99999.0f;`） | 与 `.map:3799` 丢弃证据一致，活动控制输出完全不变 | 剔除非契约 UB 观察值后，C1–C5 全量确定性控制轨迹与基线 **100% 字节一致** |
| **正例变异（活动控制常数）** | 修改 `APP/Src/task_main.c` 中 `zhili.Kp`（`.Kp = 40.0,` → `.Kp = 45.0,`） | 敏感工况立即检出偏差并定位首次分歧点 | C1 首拍即检出精确偏差：`zhili_out: -39 → -44` (`Δ=-5`)、`PWM_OUT1: -149 → -154`、`CCR1: 3451 → 3446`、`PWM_OUT2: -169 → -174`、`CCR2: 3431 → 3426`；C2 拍 6 `zhili_out: 40 → 45`；`Motor.c` 直测 C3 未受影响 |
