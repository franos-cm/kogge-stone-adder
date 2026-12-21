* SPICE NETLIST
***************************************

.SUBCKT graycell_even _G_low _G_curr _P_curr Gnext GND VDD
** N=8 EP=6 IP=0 FDC=6
M0 6 _G_low Gnext GND NMOS_VTG L=5e-08 W=1.8e-07 AD=2.52e-14 AS=1.89e-14 PD=6.4e-07 PS=5.7e-07 $X=12010 $Y=-30265 $D=5
M1 GND _G_curr 6 GND NMOS_VTG L=5e-08 W=1.8e-07 AD=1.89e-14 AS=2.52e-14 PD=5.7e-07 PS=6.4e-07 $X=12390 $Y=-30265 $D=5
M2 Gnext _P_curr 6 GND NMOS_VTG L=5e-08 W=1.8e-07 AD=1.89e-14 AS=1.89e-14 PD=5.7e-07 PS=5.7e-07 $X=13070 $Y=-30265 $D=5
M3 8 _G_low VDD VDD PMOS_VTG L=5e-08 W=3e-07 AD=4.2e-14 AS=3.15e-14 PD=8.8e-07 PS=8.1e-07 $X=12010 $Y=-29400 $D=4
M4 Gnext _P_curr 8 VDD PMOS_VTG L=5e-08 W=3e-07 AD=3.15e-14 AS=4.2e-14 PD=8.1e-07 PS=8.8e-07 $X=12390 $Y=-29400 $D=4
M5 VDD _G_curr Gnext VDD PMOS_VTG L=5e-08 W=1.5e-07 AD=1.575e-14 AS=1.575e-14 PD=5.1e-07 PS=5.1e-07 $X=13070 $Y=-29250 $D=4
.ENDS
***************************************
