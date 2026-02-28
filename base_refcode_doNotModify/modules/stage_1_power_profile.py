# modules/stage_1_power.py
import pandas as pd
import numpy as np
from statistics import mean
from scipy.optimize import brentq

def stage_1_power_profile(inputs: dict):
    
    def no_negative_values(x):
            return max(x, 0)

    def generate_pv_power_profile(P_max_kW, capacity_factor):
  
        t = np.linspace(0, 1, 24, endpoint=False)  # normalized time

        # profile generator
        def profile(n):
            return np.sin(np.pi * t).clip(0) ** n

        # error function for root finding
        def cf_error(n):
            return profile(n).mean() - capacity_factor

        # solve for n, bounded to avoid numerical issues
        n_min, n_max = 0.1, 10.0
        try:
            n_opt = brentq(cf_error, n_min, n_max)
        except ValueError:
            # CF too low/high for bounds → fallback
            n_opt = 1.0

        power = profile(n_opt) * P_max_kW

        df = pd.DataFrame({
            "Time of the day (h)": np.arange(24),
            "Operation time (h)": np.arange(24),
            "Power input (kW)": power
        })

        return df


    # GUI logic.
    # Pick between generate average daily profile or put a custom profile.
    representative_length_h=None

    #Generated.
    if inputs["used_power_profile"] == "Generated":
        Operation_df=pd.DataFrame(columns=["Time of the day (h)","Operation time (h)","Power input (kW)"])
        representative_length_h=24

        if inputs["power_profile_type"] == "PV":
            Operation_df=generate_pv_power_profile( inputs["plant_design_capacity_kw"],inputs["generated_capacity_factor"]).copy()
            
        elif inputs["power_profile_type"] == "Constant":
            Operation_df['Time of the day (h)']=np.arange(24)
            Operation_df["Operation time (h)"]=np.arange(24)
            Operation_df["Power input (kW)"] = inputs["plant_design_capacity_kw"]

        time_interval_h = int(1)
        Operation_df["Price of electricity ($USD/kWh)"] = inputs["electricity_price_usd_kwh"]
        Operation_df["month"]=-1
        plant_max_capacity_input_kW = Operation_df["Power input (kW)"].max()

    #Customized.

    elif inputs["used_power_profile"] == "Customized":
   
        # Load power profile uploaded by the user, can be yearly data or a representative one day.
        # Information must be presented in hours, and have a constant time resolution.
        power_profile_df = pd.read_csv(inputs["power_profile_path"])
        power_profile_df["Power input (kW)"] = power_profile_df["Power input (kW)"].apply(no_negative_values)

        # Infer time resolution.
        hours_list_df = power_profile_df["hours"].apply(lambda x: round(x * 60)).diff()
        hours_list = hours_list_df.values.tolist()[1:]
        time_interval_min = mean(hours_list)
        time_interval_h = round(time_interval_min / 60, 4)
        number_intervals_by_hour = round(60 / time_interval_min)

        # Infer if the data presented is from a day or a year.
        n_rows=len(power_profile_df)
        n_hours_on_data=time_interval_h*n_rows
        representative_length_h=24

        if (n_hours_on_data-24)**2<=1:
            representative_length_h=24
        
            # Build hourly profile
            time_array = np.arange(0, 24, time_interval_h)
            time_array = time_array[:24]  
            power_profile_df["hours"] = time_array
            power_profile_byh_df = pd.DataFrame(columns=power_profile_df.columns)

            for i in range(24):
                idx = i * number_intervals_by_hour
                power_profile_byh_df.loc[len(power_profile_byh_df)] = power_profile_df.iloc[idx]

            power_profile_byh_df = power_profile_byh_df.drop("hours", axis=1)
            power_profile_byh_df.insert(0, "Time of the day (h)", np.arange(0, 24))
            power_profile_byh_df.insert(0, "Operation time (h)", np.arange(0, 24))
   
            plant_max_capacity_input_kW = power_profile_byh_df["Power input (kW)"].max()

        elif (n_hours_on_data-365*24)**2<=24**2+1:
            print("Uploaded csv has representative data for a year")
            representative_length_h=365*24

            # Build hourly profile
            time_array = np.arange(0, 24*365, time_interval_h)
            time_of_day_array=time_array%24
            power_profile_df["hours"] = time_array
            power_profile_byh_df = pd.DataFrame(columns=power_profile_df.columns)

            for i in range(24*365):
                idx = i * number_intervals_by_hour
                power_profile_byh_df.loc[len(power_profile_byh_df)] = power_profile_df.iloc[idx]

            power_profile_byh_df = power_profile_byh_df.drop("hours", axis=1)
            power_profile_byh_df.insert(0, "Time of the day (h)", time_of_day_array)
            power_profile_byh_df.insert(0, "Operation time (h)", time_array)

            #Soften power input to have a constant averaged day of the month during every month.

            # Time decomposition
            power_profile_byh_df["day_index"] = (time_array // 24).astype(int)
            power_profile_byh_df["hour"] = power_profile_byh_df["Time of the day (h)"]

            days_in_month = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
            month_edges = np.cumsum([0] + days_in_month)
            
            def day_to_month(day):
                for m in range(12):
                     if month_edges[m] <= day < month_edges[m+1]:
                        return m

            power_profile_byh_df["month"] = power_profile_byh_df["day_index"].apply(day_to_month)

            #Get the representative day by month
            monthly_avg_day = (power_profile_byh_df.groupby(["month", "hour"], as_index=False)["Power input (kW)"].mean())

            #Input the average day of every month on the position of the month
            power_profile_byh_df = power_profile_byh_df.merge(monthly_avg_day, on=["month", "hour"],  suffixes=("", "_avg"))
            power_profile_byh_df["Power input (kW)"] = power_profile_byh_df["Power input (kW)_avg"]
            power_profile_byh_df = power_profile_byh_df.drop(columns=["Power input (kW)_avg"])
            power_profile_byh_df = power_profile_byh_df.drop( columns=["day_index", "hour"])


        Operation_df = power_profile_byh_df.copy()
        plant_max_capacity_input_kW = Operation_df["Power input (kW)"].max()
        
    # Define the tuple column order
    COLUMN_ORDER = ["Operation time (h)","Time of the day (h)","month","Power input (kW)","Price of electricity ($USD/kWh)"]

    # Ensure only existing columns are used
    tuple_columns = [c for c in COLUMN_ORDER if c in Operation_df.columns]

    # Convert to list of tuples
    Operation_data_tuples_list = [tuple(row) for row in Operation_df[tuple_columns].itertuples(index=False, name=None)]

    # Return results
    results = {"representative_length_h":representative_length_h,
        "profile_time_interval_h": time_interval_h,
        "max_power_kw": plant_max_capacity_input_kW,"operation_data":Operation_data_tuples_list}

    return results
