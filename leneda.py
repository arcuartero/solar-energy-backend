import requests
import pandas as pd
import matplotlib.pyplot as plt
from datetime import datetime


def download_leneda_data(start_date, end_date):
    """
    Download consumption and production data from Leneda API.
    
    Parameters:
    - start_date: Start date as string (format: "YYYY-MM-DD" or "YYYY-MM-DDTHH:MM:SSZ")
    - end_date: End date as string (format: "YYYY-MM-DD" or "YYYY-MM-DDTHH:MM:SSZ")
    
    Returns:
    - DataFrame with columns: timestamp, excesscons, excessprod
      (same format as NettedProfile.csv)
    """
    # API configuration
    BASE_URL = "https://api.leneda.lu"
    ENERGY_ID = "LUXE-LU-OH-7WJVQ"
    API_KEY = "fb13861a-880b-4aae-b2ff-96b9cebf0e68"
    METERING_POINT = "LU0000010915000000000000070606793"
    
    # Format dates if needed
    if 'T' not in start_date:
        start_date = f"{start_date}T00:00:00Z"
    if 'T' not in end_date:
        end_date = f"{end_date}T23:59:59Z"
    
    # Headers
    headers = {
        "X-API-KEY": API_KEY,
        "X-ENERGY-ID": ENERGY_ID
    }
    
    # Endpoint
    url = f"{BASE_URL}/api/metering-points/{METERING_POINT}/time-series"
    
    # Request consumption data (OBIS code 1-1:1.29.0)
    print("Downloading consumption data...")
    params_consumption = {
        "startDateTime": start_date,
        "endDateTime": end_date,
        "obisCode": "1-1:1.29.0"
    }
    
    response_consumption = requests.get(url, headers=headers, params=params_consumption)
    response_consumption.raise_for_status()
    consumption_data = response_consumption.json()
    
    # Request production data (OBIS code 1-1:2.29.0)
    print("Downloading production data...")
    params_production = {
        "startDateTime": start_date,
        "endDateTime": end_date,
        "obisCode": "1-1:2.29.0"
    }
    
    response_production = requests.get(url, headers=headers, params=params_production)
    response_production.raise_for_status()
    production_data = response_production.json()
    
    # Parse consumption data
    consumption_df = pd.DataFrame(consumption_data['items'])
    consumption_df = consumption_df[['startedAt', 'value']]
    consumption_df.columns = ['datetime', 'consumption']
    consumption_df['datetime'] = pd.to_datetime(consumption_df['datetime'])
    
    # Parse production data
    if production_data['items']:
        production_df = pd.DataFrame(production_data['items'])
        production_df = production_df[['startedAt', 'value']]
        production_df.columns = ['datetime', 'production']
        production_df['datetime'] = pd.to_datetime(production_df['datetime'])
        
        # Merge consumption and production data
        result_df = pd.merge(consumption_df, production_df, on='datetime', how='outer')
    else:
        # No production data, use consumption data and add production column with 0
        result_df = consumption_df.copy()
        result_df['production'] = 0
    
    result_df = result_df.sort_values('datetime').reset_index(drop=True)
    
    # Fill missing values with 0
    result_df['consumption'] = result_df['consumption'].fillna(0)
    result_df['production'] = result_df['production'].fillna(0)
    
    # Convert from kW to kWh (divide by 4 for 15-minute intervals)
    result_df['consumption'] = result_df['consumption'] / 4
    result_df['production'] = result_df['production'] / 4
    
    # Convert to NettedProfile.csv format
    # Consumption becomes negative excesscons, production becomes excessprod
    result_df['excesscons'] = -result_df['consumption']
    result_df['excessprod'] = result_df['production']
    
    # Rename datetime to timestamp and select final columns
    result_df = result_df.rename(columns={'datetime': 'timestamp'})
    result_df = result_df[['timestamp', 'excesscons', 'excessprod']]
    
    print(f"Downloaded {len(result_df)} records from {result_df['timestamp'].min()} to {result_df['timestamp'].max()}")
    
    return result_df


if __name__ == "__main__":
    # Example usage
    df = download_leneda_data("2025-07-01", "2025-07-31")
    print("\nFirst 10 rows:")
    print(df.head(10))
    print("\nData summary:")
    print(df.describe())
    
    # Plot consumption and production (convert back to positive values for visualization)
    plt.figure(figsize=(14, 6))
    plt.plot(df['timestamp'], -df['excesscons'], label='Consumption', color='red', linewidth=1)
    plt.plot(df['timestamp'], df['excessprod'], label='Production', color='green', linewidth=1)
    plt.xlabel('Date')
    plt.ylabel('Energy (kWh)')
    plt.title('Electricity Consumption and Production - July 2025')
    plt.legend()
    plt.grid(True, alpha=0.3)
    plt.tight_layout()
    plt.savefig('leneda_data_july_2025.png', dpi=300)
    print("\nPlot saved: leneda_data_july_2025.png")
    plt.show()
