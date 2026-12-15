# 改写对照

片段为练习而写，数据、图表、方法和结果都是假设，不能当作事实或引文。学习推理顺序和句子结构，不要照抄句子。

## 1. 背景段，从困难写到机会和限制

**不合适**
With the rapid development of smart grids, it is of great significance to develop advanced algorithms for battery scheduling.

**改写**
Distribution operators use batteries to reduce the evening peak on heavily loaded feeders. The charging schedule is determined in advance from a load forecast. If the peak occurs earlier than forecast, the battery may still be charging when the feeder is most heavily loaded. A small error in the daily forecast can therefore lead to feeder overloads. Identifying the forecast errors that affect battery scheduling can help operators avoid these overloads.

**说明**　先写谁要做什么决策，再写出错的后果。没有提前出现方法名。末句落到本文要识别的对象。

## 2. 文献段，写出方法、发现和下一段的原因

**不合适**
Wang et al. [5] studied sensor placement. Li et al. [6] also considered sensor placement under data loss. However, few studies have used the proposed method.

**改写**
Sensor placement studies determine where to install measurement devices so that system states can be estimated. Reference [5] formulated the placement as an integer program and reduced the number of devices by a third on a 118-bus system. Reference [6] required the system to remain observable after the loss of any single device, which increased the number of devices. In both studies, all measurements were assumed to arrive on time. When communication delays are considered, a placement that satisfies the observability condition may still give outdated estimates. The effect of communication delays on state estimation has therefore been examined separately.

**说明**　总起句点明这类研究要解决的问题，每篇都有方法和发现。局限具体到 *all measurements were assumed to arrive on time*，下一段自然转到通信延时。

## 3. 贡献，从操作过程改成提出了什么

**不合适**
We run the model before and after each measurement is removed and compare the results.

**改写**
A novel index, measurement importance (MI), is introduced to quantify the expected increase in state estimation error following the loss of a measurement. On this basis, measurements are ranked across operating conditions according to both the probability and the magnitude of the error increase.

**说明**　比较是手段，指标才是贡献。若指标来自已有文献，就注明来源，把贡献落在真正新增的部分。

## 4. 算法贡献，加半句效果

**不合适**
3) We propose a screening step to reduce the number of simulations. If the bound does not exceed the tolerance, the simulation is skipped. The tolerance also bounds the omitted error for each component.

**改写**
3) A bound-based screening method is developed to avoid unnecessary simulations. The solution of the relaxed problem yields an upper bound on the error of each candidate. In the test cases, screening identified the same critical components as exhaustive simulation with 90% fewer simulations.

**说明**　第一句写方法和好处，第二句写关键机理，第三句写有基准的效果。容差如何影响误差放到方法节。

## 5. 变量说明，先列式后统一解释

**不合适**
Equation (3a) describes the energy balance, where the energy flows into the battery when it is charging. Each efficiency is applied to the corresponding power.

**改写**
The operation of the battery at bus *j* satisfies
(3a) … (3d)
where *E* is the stored energy; *P*ᶜʰ and *P*ᵈⁱˢ are the charging and discharging powers; *η*ᶜʰ and *η*ᵈⁱˢ are the corresponding efficiencies; *E*ᵐⁱⁿ and *E*ᵐᵃˣ are the lower and upper limits of the stored energy; and *z* is a binary variable that equals 1 during charging and 0 during discharging.

**说明**　一句话引出整组公式，只解释符号是什么，不复述约束。

## 6. 求解步骤，去掉连续的 We

**不合适**
We first fix the tap position. Then we solve the power flow. We check how much the voltage deviates and we keep the best one.

**改写**
For each tap position, the active power injections are fixed at their measured values. The inverter reactive power outputs are then adjusted to minimize the total voltage deviation subject to the inverter ratings. A power flow calculation verifies the voltage limits for each solution. Among the solutions that satisfy all limits, the one with the smallest deviation is selected.

**说明**　固定什么、调节什么、怎样检验、如何选择都有交代。

## 7. 结果段，图表、数值、原因、总结

**不合适**
The last two columns give the numbers of simulations, based on which the reductions for the different settings can be obtained. The method demonstrates superior performance.

**改写**
As shown in Table IV, when 200 contingencies are assessed, the proposed method reduces the average computation time from 50.2 s to 14.1 s. This is because only 20 contingencies require dynamic simulation after screening. Consequently, the simulations of the remaining 180 contingencies are avoided. In contrast, when the initial operating point is close to the stability limit, 150 contingencies are retained and the computation time decreases only from 50.4 s to 41.6 s. The initial power flow calculations, which are required by both methods, take about 10 s in each test. These results demonstrate that the proposed method improves computational efficiency while identifying the same unstable cases as direct simulation in all tests.

**说明**　前后两个数值都给出，原因落到具体步骤。效果不明显的情形也写出来并解释，最后一句回答小节的问题。

## 8. 竞争方法占优时照实写

**不合适**
The proposed method shows superior overall performance in terms of accuracy and applicability.

**改写**
Table II compares the two forecasts over the same 30 days. Method A gives a lower mean absolute error than Method B (0.18 MW versus 0.21 MW). However, Method B identifies the hour of peak demand on 26 days, compared with 19 days for Method A. Since the discharge schedule depends on the peak hour, Method B is more suitable for peak shaving.

**说明**　哪种精度对应哪种决策要说清。没有调度结果时，不说运行成本下降。

## 9. 结论，从算例细节改成一般认识

**不合适**
2) In Case D, Battery 3 at bus 18 reached its limit in hours 19 and 20, and raising its rating from 0.5 to 0.6 MW reduced the peak by 0.083 MW.

**改写**
2) The benefit of increasing battery capacity depends on the timing of the peak. When the peak lasted longer than the battery could discharge, a higher power rating had little effect on peak demand.

**说明**　去掉设备、工况和小数，写出在什么条件下判断会改变。

## 10. 按批注重写，不在原句上换词

**作者批注**　太拗口了，不知道你在说什么。

**原句**
During periods of high output and low demand, a surplus that the local network cannot absorb, and which would otherwise be lost, may be made available for use beyond it.

**改写**
During periods of high PV generation and low demand, the distribution system may have surplus power. Exporting this power through the substation can help supply loads in neighboring areas.

**说明**　原句的主语和去向都不明确，换词解决不了。先写谁有什么，再写它怎样起作用。
