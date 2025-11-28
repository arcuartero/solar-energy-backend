import pandas as pd


def simulate_battery(df, start_date=None, end_date=None, max_capacity=500):
    """
    Simulate battery charging and discharging based on excess consumption and production.
    
    Parameters:
    - df: DataFrame with columns 'timestamp', 'excesscons', 'excessprod'
    - start_date: Start date for simulation (string or datetime, optional)
    - end_date: End date for simulation (string or datetime, optional)
    - max_capacity: Maximum battery capacity in kWh (default 500)
    
    Returns:
    - DataFrame with added columns 'battery' and 'grid_consumption'
    """
    # Filter dataframe by date range if provided
    df_filtered = df.copy()
    if start_date is not None:
        df_filtered = df_filtered[df_filtered['timestamp'] >= pd.to_datetime(start_date)]
    if end_date is not None:
        df_filtered = df_filtered[df_filtered['timestamp'] <= pd.to_datetime(end_date)]
    
    battery = 0
    battery_values = []
    grid_consumption = []
    battery_charged = []
    battery_discharged = []
    
    for idx, row in df_filtered.iterrows():
        excess_cons = row['excesscons']
        excess_prod = row['excessprod']
        
        charged = 0
        discharged = 0
        
        # Add excess production to battery (up to max capacity)
        if excess_prod > 0:
            available_capacity = max_capacity - battery
            energy_to_charge = min(excess_prod, available_capacity)
            battery += energy_to_charge
            charged = energy_to_charge
        
        # Subtract excess consumption from battery
        if excess_cons < 0:
            consumption_needed = abs(excess_cons)
            if battery >= consumption_needed:
                battery -= consumption_needed
                discharged = consumption_needed
                grid_consumption.append(0)
            else:
                # Battery can't cover all consumption
                discharged = battery
                remaining_consumption = consumption_needed - battery
                battery = 0
                grid_consumption.append(-remaining_consumption)
        else:
            grid_consumption.append(0)
        
        battery_values.append(battery)
        battery_charged.append(charged)
        battery_discharged.append(discharged)
    
    # Add new columns to filtered dataframe
    df_filtered['battery'] = battery_values
    df_filtered['grid_consumption'] = grid_consumption
    df_filtered['battery_charged'] = battery_charged
    df_filtered['battery_discharged'] = battery_discharged
    
    return df_filtered


def get_current_state(battery_df):
    """
    Get the current state of the battery (state at end of timeframe).
    
    Parameters:
    - battery_df: DataFrame from simulate_battery with battery data
    
    Returns:
    - Float: Battery state in kWh at the end of the timeframe
    """
    return battery_df['battery'].iloc[-1]


def get_additional_selfconsumption(summary_df):
    """
    Get the total additional self-consumption.
    
    Parameters:
    - summary_df: DataFrame from monthly_summary
    
    Returns:
    - Float: Total energy charged into battery in kWh
    """
    return summary_df['energy_charged_kwh'].sum()


def get_total_gain(summary_df):
    """
    Get the total financial gain.
    
    Parameters:
    - summary_df: DataFrame from monthly_summary
    
    Returns:
    - Float: Total gain in euros
    """
    return summary_df['total_gain_euros'].sum()


def monthly_summary(battery_df, price_df, monthly_fee, grid_price=0.13):
    """
    Calculate monthly financial summary of battery usage.
    
    Parameters:
    - battery_df: DataFrame from simulate_battery with battery data
    - price_df: DataFrame with columns 'Month' and 'MWSolar' (injection price in cents/kWh)
    - monthly_fee: Fixed monthly fee for battery in euros
    - grid_price: Price for electricity drawn from grid in cents/kWh (default 13)
    
    Returns:
    - DataFrame with monthly summary (all monetary values in euros)
    """
    # Add year-month column to battery data
    battery_df['year_month'] = battery_df['timestamp'].dt.to_period('M')
    
    # Prepare price dataframe
    price_df = price_df.copy()
    price_df['year_month'] = pd.to_datetime(price_df['Month'], format='%m/%y').dt.to_period('M')
    
    # Group by month
    monthly_data = []
    prev_stored_value = 0
    
    for period in battery_df['year_month'].unique():
        month_data = battery_df[battery_df['year_month'] == period]
        
        # Get injection price for this month
        price_row = price_df[price_df['year_month'] == period]
        if len(price_row) > 0:
            injection_price = price_row['MWSolar'].values[0]
        else:
            injection_price = 0
        
        # Calculate values
        total_charged = month_data['battery_charged'].sum()
        total_discharged = month_data['battery_discharged'].sum()
        end_battery_state = month_data['battery'].iloc[-1]
        
        # Money stored in battery (energy * grid price, converted to euros)
        stored_value_euros = end_battery_state * grid_price / 100
        
        # Variation of stored money compared to previous month
        stored_value_variation_euros = stored_value_euros - prev_stored_value
        
        # Financial calculations (convert cents to euros)
        loss_not_injecting_euros = -total_charged * injection_price / 100
        gain_not_drawing_euros = total_discharged * grid_price / 100
        
        # Total gain includes the variation in stored value
        total_gain_euros = loss_not_injecting_euros + gain_not_drawing_euros + stored_value_variation_euros - monthly_fee
        
        monthly_data.append({
            'month_year': str(period),
            'injection_price_cents_kwh': injection_price,
            'energy_charged_kwh': total_charged,
            'energy_discharged_kwh': total_discharged,
            'battery_end_state_kwh': end_battery_state,
            'stored_value_euros': stored_value_euros,
            'stored_value_variation_euros': stored_value_variation_euros,
            'loss_not_injecting_euros': loss_not_injecting_euros,
            'gain_not_drawing_euros': gain_not_drawing_euros,
            'total_gain_euros': total_gain_euros
        })
        
        # Update previous stored value for next iteration
        prev_stored_value = stored_value_euros
    
    return pd.DataFrame(monthly_data)
