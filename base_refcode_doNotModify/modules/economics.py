#economics.py 

def economics(
    yearly_balances_df,
    BOL_yearly_hydrogen_production,
    discount_rate,
    electrolyzer_lifetime_years,
    operation_and_maintenance_cost_USD_per_year,
    selling_price_hydrogen_USD_per_kg,
    total_project_capex):

    LCOH_df=yearly_balances_df.copy()

    #Adding the CAPEX and Operation costs to the dataframe.
    LCOH_df["Capital expenses ($USD)"]=0
    LCOH_df.loc[0,"Capital expenses ($USD)"]=total_project_capex

    #Adding Extra capex at different years.
    #LCOH_df.loc[9,"Capital expenses ($USD)"]=Energy_storage_cost
    #LCOH_df.loc[19,"Capital expenses ($USD)"]=Energy_storage_cost

    LCOH_df["O&M costs ($USD)"]=operation_and_maintenance_cost_USD_per_year
    LCOH_df["Yearly revenue ($USD)"]=LCOH_df["Amount of hydrogen produced (kg)"]*selling_price_hydrogen_USD_per_kg
    LCOH_df["Yearly costs ($USD)"]=LCOH_df["Electricity cost ($USD)"]+LCOH_df["Stack replacement cost ($USD)"]+LCOH_df["Capital expenses ($USD)"]+LCOH_df["O&M costs ($USD)"]
    LCOH_df["Yearly Opex ($USD)"]=LCOH_df["Electricity cost ($USD)"]+LCOH_df["Stack replacement cost ($USD)"]+LCOH_df["O&M costs ($USD)"]
    Yearly_opex_list=LCOH_df["Yearly Opex ($USD)"].values.tolist()

    #Iterate over the years and obtain the levelyzed values.
    for years in range(0,len(LCOH_df)):
        LCOH_df.loc[years,"Levelyzed electricity cost ($USD)"]=LCOH_df["Electricity cost ($USD)"].loc[years]/(1+discount_rate)**years
        LCOH_df.loc[years,"Levelyzed replacement cost ($USD)"]=LCOH_df["Stack replacement cost ($USD)"].loc[years]/(1+discount_rate)**years
        LCOH_df.loc[years,"Levelyzed O&M costs ($USD)"]=LCOH_df["O&M costs ($USD)"].loc[years]/(1+discount_rate)**years
        LCOH_df.loc[years,"Levelyzed amount of H2 produced (kg)"]=LCOH_df["Amount of hydrogen produced (kg)"].loc[years]/(1+discount_rate)**years
        LCOH_df.loc[years,"Levelyzed Capital expenses ($USD)"]=LCOH_df["Capital expenses ($USD)"].loc[years]/(1+discount_rate)**years
        LCOH_df.loc[years,"Levelyzed total cost ($USD)"]=LCOH_df["Levelyzed electricity cost ($USD)"].loc[years]+LCOH_df["Levelyzed replacement cost ($USD)"].loc[years]+LCOH_df["Levelyzed Capital expenses ($USD)"].loc[years]+LCOH_df.loc[years,"Levelyzed O&M costs ($USD)"]
        LCOH_df.loc[years,"Levelyzed revenue ($USD)"]=LCOH_df["Yearly revenue ($USD)"].loc[years]/(1+discount_rate)**years

    #Accumulated levelyzed Values.
    Accumulated_levelized_costs_list=[]
    Accumulated_levelized_revenue_list=[]
    Accumulated_levelized_margin_list=[]
    Accumulated_levelized_hydrogen_production_list=[]
    Accumulated_hydrogen_production_list=[]
    Accumulated_costs_list=[]

    Accumulated_levelized_costs_variable=0
    Accumulated_levelized_revenue_variable=0
    Accumulated_levelized_margin_variable=0
    Accumulated_levelized_hydrogen_production_variable=0
    Accumulated_hydrogen_production_variable=0
    Accumulated_costs_variable=0

    for years in range(0,len(LCOH_df)):
        Accumulated_levelized_costs_variable=Accumulated_levelized_costs_variable+LCOH_df.loc[years,"Levelyzed total cost ($USD)"]
        Accumulated_levelized_costs_list.append(Accumulated_levelized_costs_variable)
        Accumulated_levelized_revenue_variable=Accumulated_levelized_revenue_variable+LCOH_df.loc[years,"Levelyzed revenue ($USD)"]
        Accumulated_levelized_revenue_list.append(Accumulated_levelized_revenue_variable)
        Accumulated_levelized_margin_variable=Accumulated_levelized_margin_variable+(LCOH_df.loc[years,"Levelyzed revenue ($USD)"]-LCOH_df.loc[years,"Levelyzed total cost ($USD)"])/10**6
        Accumulated_levelized_margin_list.append(Accumulated_levelized_margin_variable)
        Accumulated_hydrogen_production_variable=Accumulated_hydrogen_production_variable+LCOH_df.loc[years,"Amount of hydrogen produced (kg)"]
        Accumulated_hydrogen_production_list.append(Accumulated_hydrogen_production_variable)
        Accumulated_costs_variable=Accumulated_costs_variable+LCOH_df.loc[years,"Yearly costs ($USD)"]
        Accumulated_costs_list.append(Accumulated_costs_variable)
        Accumulated_levelized_hydrogen_production_variable=Accumulated_levelized_hydrogen_production_variable+LCOH_df.loc[years,"Levelyzed amount of H2 produced (kg)"]
        Accumulated_levelized_hydrogen_production_list.append(Accumulated_levelized_hydrogen_production_variable)

    project_net_actual_value=round(Accumulated_levelized_margin_list[-1], 2)

    LCOH_df["Accumulated levelized revenue ($USD)"]=Accumulated_levelized_revenue_list
    LCOH_df["Accumulated levelized costs ($USD)"]=Accumulated_levelized_costs_list
    LCOH_df["Accumulated levelized margin (M$USD)"]=Accumulated_levelized_margin_list
    LCOH_df["Accumulated hydrogen production (kg)"]=Accumulated_hydrogen_production_list
    LCOH_df["Accumulated costs ($USD)"] = Accumulated_costs_list
    LCOH_df["Accumulated levelized hydrogen production (kg)"]=Accumulated_levelized_hydrogen_production_list
    LCOH_df["Yearly accumulated levelized cost of hydrogen ($USD/kg)"]=LCOH_df["Accumulated levelized costs ($USD)"]/LCOH_df["Accumulated levelized hydrogen production (kg)"]

    #Adding condition.
    #print(repositioncost_yearly_value_list)
    #print(hours_processed/24/365)
    Total_H2_Produced_ton=(round(LCOH_df.loc[len(LCOH_df)-1,"Accumulated hydrogen production (kg)"]/1000))
    yearly_average_H2_produced=Total_H2_Produced_ton*1000/electrolyzer_lifetime_years

        
    #LCOH_project_value=LCOH_df["Levelyzed cost over production ($US/kg)"].sum()
    LCOH_df.loc['Total']=LCOH_df.sum()
    LCOH_df["Levelyzed cost over production ($USD/kg)"]=0
    LCOH_df["Levelyzed cost over production ($USD/kg)"]=LCOH_df["Levelyzed total cost ($USD)"]/LCOH_df["Levelyzed amount of H2 produced (kg)"]

    #Distribution of LCOH.

    LCOH_final_value=round(LCOH_df.loc["Total","Levelyzed cost over production ($USD/kg)"],2)
    levelized_electricity_cost=LCOH_df.loc["Total","Levelyzed electricity cost ($USD)"]
    levelyzed_OandM_cost=LCOH_df.loc["Total","Levelyzed O&M costs ($USD)"]
    levelyzed_production_h2=LCOH_df.loc["Total","Levelyzed amount of H2 produced (kg)"]
    levelyzed_stack_reposition_cost=LCOH_df.loc["Total","Levelyzed replacement cost ($USD)"]


    LCOH_df=LCOH_df.round(3)
    
    electricity_LCOH_contribution=round(levelized_electricity_cost/levelyzed_production_h2,2)
    CAPEX_LCOH_contribution=round(total_project_capex/levelyzed_production_h2,2)
    stackreposition_LCOH_contribution=round(levelyzed_stack_reposition_cost/levelyzed_production_h2,2)
    OandM_LCOH_contribution=round(levelyzed_OandM_cost/levelyzed_production_h2,2)

    LCOH_contribution_dict={
        "electricity_LCOH_contribution":electricity_LCOH_contribution,
        "CAPEX_LCOH_contribution":CAPEX_LCOH_contribution,
        "stackreposition_LCOH_contribution":stackreposition_LCOH_contribution,
        "OandM_LCOH_contribution":OandM_LCOH_contribution}

    #Yearly production
    first_year_H2_production= round(float(LCOH_df["Amount of hydrogen produced (kg)"].loc[0]))
    #second_year_H2_production=round(float(LCOH_df["Amount of hydrogen produced (kg)"].loc[1]))
    H2_yearly_drop=BOL_yearly_hydrogen_production-first_year_H2_production

    first_year_Electricity_consumption= round(float(LCOH_df["Electricity consumption (kWh)"].loc[0]))
    second_year_Electricity_consumption=round(float(LCOH_df["Electricity consumption (kWh)"].loc[1]))
    Electricity_consumption_yearly_increase=second_year_Electricity_consumption-first_year_Electricity_consumption

    first_year_Electricitycost= round(float(LCOH_df["Electricity cost ($USD)"].loc[0]))
    second_year_Electricitycost=round(float(LCOH_df["Electricity cost ($USD)"].loc[1]))
    Electricitycost_yearly_increase=second_year_Electricitycost-first_year_Electricitycost

    return{
        "LCOH ($USD/kg)":LCOH_final_value,
        "LCOH_data":LCOH_df,
        "contributions_dict":LCOH_contribution_dict}