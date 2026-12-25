#requires -Version 5.1
param([string]$ConfigPath = '')

if ([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA') { throw 'Запустите Studio через powershell.exe -STA.' }
Add-Type -AssemblyName PresentationFramework,PresentationCore,WindowsBase
$path = $ConfigPath
$managerFile = Join-Path $PSScriptRoot 'freehand-manager.ps1'
if (-not (Get-Command $managerFile).Parameters.ContainsKey('LibraryOnly')) { throw 'Обновите FH Menu: требуется -LibraryOnly.' }
. (Join-Path $PSScriptRoot "freehand-manager.ps1") -ConfigPath $path -LibraryOnly

[xml]$layout = @'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation" xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
 Title="Freehand Studio" Width="992" Height="696" MinWidth="780" MinHeight="524" WindowStartupLocation="CenterScreen"
 Background="{DynamicResource Page}" Foreground="{DynamicResource Text}" FontFamily="Segoe UI" FontSize="14" UseLayoutRounding="True" TextOptions.TextFormattingMode="Display">
 <Window.Resources>
  <Style TargetType="Button">
   <Setter Property="Background" Value="Transparent"/><Setter Property="Foreground" Value="{DynamicResource ControlText}"/>
   <Setter Property="BorderBrush" Value="Transparent"/><Setter Property="Padding" Value="12,7"/>
   <Setter Property="Cursor" Value="Hand"/><Setter Property="FontWeight" Value="SemiBold"/>
   <Setter Property="Template"><Setter.Value><ControlTemplate TargetType="Button">
    <Grid>
     <Border Background="{TemplateBinding Background}" BorderBrush="{TemplateBinding BorderBrush}" BorderThickness="1" CornerRadius="9"/>
     <Border x:Name="hover" CornerRadius="9"/>
     <ContentPresenter Margin="{TemplateBinding Padding}" VerticalAlignment="Center" HorizontalAlignment="{TemplateBinding HorizontalContentAlignment}"/>
    </Grid>
    <ControlTemplate.Triggers>
     <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="hover" Property="Background" Value="{DynamicResource Over}"/></Trigger>
     <Trigger Property="IsPressed" Value="True"><Setter TargetName="hover" Property="Background" Value="{DynamicResource Down}"/></Trigger>
     <Trigger Property="IsKeyboardFocused" Value="True"><Setter Property="BorderBrush" Value="{DynamicResource Focus}"/></Trigger>
     <Trigger Property="IsEnabled" Value="False"><Setter Property="Opacity" Value="0.5"/></Trigger>
    </ControlTemplate.Triggers>
   </ControlTemplate></Setter.Value></Setter>
  </Style>
  <Style x:Key="icon" TargetType="Button" BasedOn="{StaticResource {x:Type Button}}">
   <Setter Property="Width" Value="36"/><Setter Property="Height" Value="36"/><Setter Property="Padding" Value="0"/>
   <Setter Property="FontFamily" Value="Segoe MDL2 Assets"/><Setter Property="FontSize" Value="16"/>
   <Setter Property="FontWeight" Value="Normal"/><Setter Property="Foreground" Value="{DynamicResource IconText}"/>
  </Style>
  <Style x:Key="option" TargetType="Button" BasedOn="{StaticResource {x:Type Button}}">
   <Setter Property="HorizontalContentAlignment" Value="Left"/><Setter Property="Height" Value="36"/>
   <Setter Property="FontWeight" Value="Normal"/>
  </Style>
  <Style TargetType="TextBox">
   <Setter Property="Background" Value="Transparent"/><Setter Property="BorderThickness" Value="0"/>
   <Setter Property="Foreground" Value="{DynamicResource Text}"/><Setter Property="VerticalContentAlignment" Value="Center"/><Setter Property="CaretBrush" Value="{DynamicResource Text}"/>
  </Style>
  <Style x:Key="muted" TargetType="TextBlock">
   <Setter Property="FontSize" Value="12"/><Setter Property="Foreground" Value="{DynamicResource Muted}"/>
   <Setter Property="VerticalAlignment" Value="Center"/><Setter Property="TextTrimming" Value="CharacterEllipsis"/>
  </Style>
  <Style TargetType="ContextMenu">
   <Setter Property="FontSize" Value="14"/><Setter Property="HasDropShadow" Value="False"/>
   <Setter Property="Template"><Setter.Value><ControlTemplate TargetType="ContextMenu">
    <Border CornerRadius="10" Padding="5" Background="{DynamicResource Popup}" BorderBrush="{DynamicResource Outline}" BorderThickness="1">
     <ItemsPresenter/>
    </Border>
   </ControlTemplate></Setter.Value></Setter>
  </Style>
  <Style TargetType="MenuItem">
   <Setter Property="Foreground" Value="{DynamicResource ControlText}"/>
   <Setter Property="Template"><Setter.Value><ControlTemplate TargetType="MenuItem">
    <Border x:Name="cell" Background="Transparent" CornerRadius="6" Padding="8,7,16,7">
     <DockPanel><TextBlock Width="22" x:Name="mark" Text="&#xE73E;" FontFamily="Segoe MDL2 Assets" FontSize="12" VerticalAlignment="Center" Visibility="Hidden"/>
      <ContentPresenter ContentSource="Header" RecognizesAccessKey="True" VerticalAlignment="Center"/>
     </DockPanel>
    </Border>
    <ControlTemplate.Triggers>
     <Trigger Property="IsChecked" Value="True"><Setter TargetName="mark" Property="Visibility" Value="Visible"/></Trigger>
     <Trigger Property="IsHighlighted" Value="True"><Setter TargetName="cell" Property="Background" Value="{DynamicResource Selected}"/></Trigger>
     <Trigger Property="IsEnabled" Value="False"><Setter Property="Foreground" Value="{DynamicResource Muted}"/><Setter Property="Opacity" Value="0.75"/></Trigger>
    </ControlTemplate.Triggers>
   </ControlTemplate></Setter.Value></Setter>
  </Style>
  <Style TargetType="ComboBoxItem">
   <Setter Property="Foreground" Value="{DynamicResource Text}"/>
   <Setter Property="Template"><Setter.Value><ControlTemplate TargetType="ComboBoxItem">
    <Border Name="itemBox" CornerRadius="6" Padding="10,7" Background="Transparent"><ContentPresenter/></Border>
    <ControlTemplate.Triggers>
     <Trigger Property="IsSelected" Value="True"><Setter TargetName="itemBox" Property="Background" Value="{DynamicResource Selected}"/></Trigger>
     <Trigger Property="IsHighlighted" Value="True"><Setter TargetName="itemBox" Property="Background" Value="{DynamicResource Hover}"/></Trigger>
    </ControlTemplate.Triggers>
   </ControlTemplate></Setter.Value></Setter>
  </Style>
  <Style TargetType="ComboBox">
   <Setter Property="Foreground" Value="{DynamicResource Text}"/>
   <Setter Property="Template"><Setter.Value><ControlTemplate TargetType="ComboBox">
    <Grid>
     <ToggleButton IsChecked="{Binding IsDropDownOpen,Mode=TwoWay,RelativeSource={RelativeSource TemplatedParent}}" Focusable="False" ClickMode="Press">
      <ToggleButton.Template><ControlTemplate TargetType="ToggleButton">
       <Border Name="comboBoxFace" CornerRadius="9" Background="{DynamicResource Field}" BorderThickness="1" BorderBrush="{DynamicResource Outline}"/>
       <ControlTemplate.Triggers><Trigger Property="IsMouseOver" Value="True"><Setter TargetName="comboBoxFace" Property="Background" Value="{DynamicResource Hover}"/></Trigger></ControlTemplate.Triggers>
      </ControlTemplate></ToggleButton.Template>
     </ToggleButton>
     <ContentPresenter IsHitTestVisible="False" Content="{TemplateBinding SelectionBoxItem}" ContentTemplate="{TemplateBinding SelectionBoxItemTemplate}" Margin="11,4,30,4" VerticalAlignment="Center"/>
     <Path IsHitTestVisible="False" HorizontalAlignment="Right" Margin="0,0,12,0" VerticalAlignment="Center" Data="M0,0 L4,4 8,0" Stroke="{DynamicResource Muted}" StrokeThickness="1.5"/>
     <Popup Name="PART_Popup" Placement="Bottom" AllowsTransparency="True" IsOpen="{TemplateBinding IsDropDownOpen}" Focusable="False">
      <Border Width="{Binding ActualWidth, RelativeSource={RelativeSource TemplatedParent}}" MaxHeight="320" Background="{DynamicResource Popup}" BorderBrush="{DynamicResource Outline}" BorderThickness="1" CornerRadius="10" Padding="4" Margin="0,3,0,0">
       <ScrollViewer VerticalScrollBarVisibility="Auto" HorizontalScrollBarVisibility="Disabled" CanContentScroll="True"><ItemsPresenter KeyboardNavigation.DirectionalNavigation="Contained"/></ScrollViewer>
      </Border>
     </Popup>
    </Grid>
    <ControlTemplate.Triggers><Trigger Property="IsEnabled" Value="False"><Setter Property="Opacity" Value="0.6"/></Trigger></ControlTemplate.Triggers>
   </ControlTemplate></Setter.Value></Setter>
  </Style>
  <Style TargetType="ScrollBar">
   <Setter Property="Template"><Setter.Value><ControlTemplate TargetType="ScrollBar">
    <Grid Background="Transparent" Margin="3,2">
     <Track x:Name="PART_Track" IsDirectionReversed="True" Orientation="Vertical">
      <Track.DecreaseRepeatButton><RepeatButton Command="ScrollBar.PageUpCommand" Opacity="0" Focusable="False"/></Track.DecreaseRepeatButton>
      <Track.Thumb><Thumb><Thumb.Template><ControlTemplate TargetType="Thumb">
       <Border Background="{DynamicResource Thumb}" CornerRadius="5" Margin="1,0"/>
      </ControlTemplate></Thumb.Template></Thumb></Track.Thumb>
      <Track.IncreaseRepeatButton><RepeatButton Command="ScrollBar.PageDownCommand" Opacity="0" Focusable="False"/></Track.IncreaseRepeatButton>
     </Track>
    </Grid>
   </ControlTemplate></Setter.Value></Setter>
  </Style>
  <Style TargetType="ListBoxItem">
   <Setter Property="HorizontalContentAlignment" Value="Stretch"/>
   <Setter Property="Template"><Setter.Value><ControlTemplate TargetType="ListBoxItem">
    <Border x:Name="row" BorderThickness="0,1,0,0" BorderBrush="{DynamicResource Line}" Background="{DynamicResource Panel}" Padding="14,0,8,0" Height="54">
     <ContentPresenter VerticalAlignment="Center"/>
    </Border>
    <ControlTemplate.Triggers>
     <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="row" Property="Background" Value="{DynamicResource Hover}"/></Trigger>
     <Trigger Property="IsSelected" Value="True"><Setter TargetName="row" Property="Background" Value="{DynamicResource Selected}"/></Trigger>
    </ControlTemplate.Triggers>
   </ControlTemplate></Setter.Value></Setter>
  </Style>
  <DataTemplate x:Key="meter">
   <Grid Margin="2,0,14,0" ToolTip="{Binding Tip}">
    <Grid.ColumnDefinitions><ColumnDefinition Width="36"/><ColumnDefinition/><ColumnDefinition Width="54"/></Grid.ColumnDefinitions>
    <TextBlock Foreground="{DynamicResource Text}" Text="{Binding Percent}" FontSize="13" FontWeight="SemiBold" VerticalAlignment="Center"/>
    <ProgressBar Grid.Column="1" Height="5" Minimum="0" Maximum="100" Value="{Binding Value, Mode=OneWay}" Foreground="{Binding Color}" Background="{DynamicResource Track}">
     <ProgressBar.Template><ControlTemplate TargetType="ProgressBar">
      <Border x:Name="PART_Track" Background="{TemplateBinding Background}" CornerRadius="3">
       <Border x:Name="PART_Indicator" Background="{TemplateBinding Foreground}" CornerRadius="3" HorizontalAlignment="Left"/>
      </Border>
     </ControlTemplate></ProgressBar.Template>
    </ProgressBar>
    <TextBlock Grid.Column="2" Text="{Binding Reset}" Style="{StaticResource muted}" HorizontalAlignment="Right"/>
   </Grid>
  </DataTemplate>
 </Window.Resources>
 <Grid>
  <Grid Name="Main" Margin="26,20,26,15">
   <Grid.RowDefinitions><RowDefinition Height="Auto"/><RowDefinition Height="Auto"/><RowDefinition/></Grid.RowDefinitions>
   <DockPanel>
    <Button DockPanel.Dock="Right" Name="Settings" Style="{StaticResource icon}" Content="&#xE713;" Margin="10,0,0,0" ToolTip="Настройки и действия" AutomationProperties.Name="Настройки и действия"/>
    <Button DockPanel.Dock="Right" Name="Quick" Height="40" Padding="17,0" Background="{DynamicResource Primary}" Foreground="White" ToolTip="Enter · следующий доступный профиль с остатком больше 10%">
     <StackPanel Orientation="Horizontal"><TextBlock Text="Быстрый запуск"/><TextBlock Text="&#x21B5;" FontFamily="Segoe UI Symbol" Margin="14,0,0,0" Foreground="#DDD8FF"/></StackPanel>
    </Button>
    <StackPanel Orientation="Horizontal" VerticalAlignment="Center">
     <Border CornerRadius="10" Background="{DynamicResource Primary}" Width="34" Height="34">
      <Path Data="M0,0 L18,0 15,4 0,4 Z M0,7 L13,7 10,11 0,11 Z M0,14 L8,14 5,18 0,18 Z" Fill="White" HorizontalAlignment="Center" VerticalAlignment="Center"/>
     </Border>
     <TextBlock FontSize="21" FontWeight="SemiBold" VerticalAlignment="Center" Margin="11,0,0,0">Freehand <Run Foreground="{DynamicResource Muted}" FontWeight="Normal">Studio</Run></TextBlock>
    </StackPanel>
   </DockPanel>
   <StackPanel Grid.Row="1" Orientation="Horizontal" Margin="0,15,0,8" KeyboardNavigation.TabNavigation="Local">
    <Button Name="TabProfiles" Content="Профили" Padding="14,8" AutomationProperties.Name="Раздел Профили"/>
    <Button Name="TabAuto" Content="Авто" Padding="14,8" AutomationProperties.Name="Раздел Авторежим"/>
    <Button Name="TabStats" Content="Статистика" Padding="14,8" AutomationProperties.Name="Раздел Статистика"/>
   </StackPanel>
   <Grid Name="ProfilesPane" Grid.Row="2">
    <Grid.RowDefinitions><RowDefinition Height="Auto"/><RowDefinition/><RowDefinition Height="Auto"/></Grid.RowDefinitions>
   <DockPanel Grid.Row="0" Margin="0,6,0,12">
    <Border DockPanel.Dock="Right" Width="238" Background="{DynamicResource Panel}" BorderBrush="{DynamicResource Outline}" BorderThickness="1" CornerRadius="9" Height="36">
     <Grid Margin="12,0,10,0">
      <TextBlock Text="&#xE721;" FontFamily="Segoe MDL2 Assets" Foreground="{DynamicResource Muted}" VerticalAlignment="Center"/>
      <TextBlock Name="Hint" Text="Поиск по номеру или почте" Margin="25,0,0,0" Foreground="{DynamicResource Muted}" VerticalAlignment="Center" FontSize="13"/>
      <TextBox Name="Search" ToolTip="Поиск · Ctrl+F" AutomationProperties.Name="Поиск по номеру или почте" Margin="22,0,0,0"/>
     </Grid>
    </Border>
    <Button DockPanel.Dock="Left" Name="Filter" Margin="-6,0,0,0" Padding="7,4" ToolTip="Фильтр профилей">
     <Button.ContextMenu><ContextMenu>
      <MenuItem Tag="All"/><MenuItem Tag="Configured"/><MenuItem Tag="Opened"/><MenuItem Tag="Servers"/><MenuItem Tag="Empty"/>
     </ContextMenu></Button.ContextMenu>
     <StackPanel Orientation="Horizontal">
      <TextBlock Name="Heading" FontSize="16" VerticalAlignment="Center"/>
      <TextBlock Name="Found" FontWeight="Normal" FontSize="14" Foreground="{DynamicResource Muted}" VerticalAlignment="Center" Margin="8,1,10,0"/>
      <TextBlock Text="&#xE70D;" FontFamily="Segoe MDL2 Assets" FontSize="11" Foreground="{DynamicResource IconText}" VerticalAlignment="Center"/>
     </StackPanel>
    </Button>
    <Button Name="NewSlot" Style="{StaticResource icon}" Content="&#xE710;" FontSize="14" HorizontalAlignment="Left" ToolTip="Открыть новый пустой профиль" AutomationProperties.Name="Открыть новый пустой профиль"/>
   </DockPanel>
   <Border Grid.Row="1" CornerRadius="13" Background="{DynamicResource Panel}" BorderThickness="1" BorderBrush="{DynamicResource Outline}" Padding="1,0,1,8">
    <Grid><Grid.RowDefinitions><RowDefinition Height="41"/><RowDefinition/></Grid.RowDefinitions>
     <Grid Name="Columns" Margin="14,0,8,0">
      <Grid.ColumnDefinitions><ColumnDefinition Width="42"/><ColumnDefinition Width="1.35*"/><ColumnDefinition Width="94"/><ColumnDefinition/><ColumnDefinition/><ColumnDefinition Width="100"/></Grid.ColumnDefinitions>
      <TextBlock Text="№" Style="{StaticResource muted}"/>
      <TextBlock Grid.Column="1" Text="Профиль" Style="{StaticResource muted}"/>
      <TextBlock Grid.Column="2" Text="Статус" Style="{StaticResource muted}"/>
      <DockPanel Grid.Column="3" Margin="2,0,14,0"><TextBlock Text="5 часов" Style="{StaticResource muted}"/><TextBlock Text="Сброс" HorizontalAlignment="Right" Style="{StaticResource muted}"/></DockPanel>
      <DockPanel Grid.Column="4" Margin="2,0,14,0"><TextBlock Text="Неделя" Style="{StaticResource muted}"/><TextBlock Text="Сброс" HorizontalAlignment="Right" Style="{StaticResource muted}"/></DockPanel>
      <TextBlock Grid.Column="5" Text="В работе" Style="{StaticResource muted}" Margin="2,0,0,0"/>
     </Grid>
     <ListBox Grid.Row="1" Name="Profiles" BorderThickness="0" Background="Transparent" ScrollViewer.HorizontalScrollBarVisibility="Disabled" VirtualizingPanel.VirtualizationMode="Recycling" ScrollViewer.CanContentScroll="True" VirtualizingPanel.ScrollUnit="Pixel">
      <ListBox.ContextMenu><ContextMenu><MenuItem Tag="launch" Header="Открыть профиль"/><MenuItem Tag="link" Header="Подключить лимиты"/><Separator Margin="6,4"><Separator.Template><ControlTemplate TargetType="Separator"><Border Height="1" Background="{DynamicResource Outline}"/></ControlTemplate></Separator.Template></Separator><MenuItem Tag="stop" Header="Остановить сервер" Foreground="{DynamicResource Danger}"/>
       <MenuItem Tag="reset" Header="Очистить профиль…" Foreground="{DynamicResource Danger}"/>
      </ContextMenu></ListBox.ContextMenu>
      <ListBox.ItemTemplate><DataTemplate>
       <Grid>
        <Grid.ColumnDefinitions><ColumnDefinition Width="42"/><ColumnDefinition Width="1.35*"/><ColumnDefinition Width="94"/><ColumnDefinition/><ColumnDefinition/><ColumnDefinition Width="100"/></Grid.ColumnDefinitions>
        <TextBlock Text="{Binding Id}" Style="{StaticResource muted}" FontSize="13"/>
        <DockPanel Grid.Column="1" VerticalAlignment="Center" Margin="0,0,14,0" ToolTip="{Binding Details}">
         <TextBlock DockPanel.Dock="Right" Text="{Binding Plan}" Style="{StaticResource muted}" Foreground="{Binding PlanTone}" Margin="6,0,0,0" MaxWidth="78"/>
         <StackPanel>
         <TextBlock Text="{Binding Account}" FontWeight="SemiBold" Foreground="{Binding AccountColor}" TextTrimming="CharacterEllipsis"/>
         <TextBlock Text="{Binding Expiry}" Style="{StaticResource muted}" FontSize="11" ToolTip="{Binding Expiry}"/>
         </StackPanel>
        </DockPanel>
        <StackPanel Grid.Column="2" Orientation="Horizontal" VerticalAlignment="Center" ToolTip="{Binding WindowInfo}">
         <Ellipse Height="7" Width="7" Fill="{Binding Dot}" Margin="0,1,8,0"/>
         <TextBlock Text="{Binding Status}" Foreground="{Binding Ink}" FontSize="13"/>
        </StackPanel>
        <ContentControl Grid.Column="3" Content="{Binding Five}" HorizontalContentAlignment="Stretch" VerticalContentAlignment="Center" ContentTemplate="{StaticResource meter}" Visibility="{Binding Quotas}"/>
        <ContentControl Grid.Column="4" Content="{Binding Week}" HorizontalContentAlignment="Stretch" VerticalContentAlignment="Center" ContentTemplate="{StaticResource meter}" Visibility="{Binding Quotas}"/>
        <TextBlock Grid.Column="3" Grid.ColumnSpan="2" Text="{Binding Message}" Visibility="{Binding ShowMessage}" Margin="2,0,10,0" ToolTip="{Binding Summary}" Foreground="{Binding Tone}" Style="{StaticResource muted}"/>
        <StackPanel Grid.Column="5" Orientation="Horizontal" VerticalAlignment="Center">
         <Button Tag="enable" Width="38" Height="32" Padding="2" IsEnabled="{Binding CanToggle}" ToolTip="{Binding ToggleTip}" AutomationProperties.Name="{Binding ToggleTip}">
          <Grid Width="32" Height="18">
           <Border CornerRadius="9">
            <Border.Style><Style TargetType="Border"><Setter Property="Background" Value="{DynamicResource Track}"/>
             <Style.Triggers><DataTrigger Binding="{Binding Enabled}" Value="True"><Setter Property="Background" Value="{DynamicResource Primary}"/></DataTrigger></Style.Triggers>
            </Style></Border.Style>
           </Border>
           <Ellipse Fill="White" Height="12" Width="12" Margin="3,0" VerticalAlignment="Center">
            <Ellipse.Style><Style TargetType="Ellipse"><Setter Property="HorizontalAlignment" Value="Left"/><Style.Triggers><DataTrigger Binding="{Binding Enabled}" Value="True"><Setter Property="HorizontalAlignment" Value="Right"/></DataTrigger></Style.Triggers></Style></Ellipse.Style>
           </Ellipse>
          </Grid>
         </Button>
         <Button Tag="open" IsEnabled="{Binding CanOpen}" Content="&#xE8A7;" Width="30" Height="32" ToolTip="Открыть профиль" AutomationProperties.Name="Открыть профиль">
          <Button.Style><Style TargetType="Button" BasedOn="{StaticResource icon}">
           <Setter Property="Opacity" Value="0"/>
           <Style.Triggers>
            <DataTrigger Binding="{Binding IsMouseOver, RelativeSource={RelativeSource AncestorType=ListBoxItem}}" Value="True"><Setter Property="Opacity" Value="1"/></DataTrigger>
            <DataTrigger Binding="{Binding IsSelected, RelativeSource={RelativeSource AncestorType=ListBoxItem}}" Value="True"><Setter Property="Opacity" Value="1"/></DataTrigger>
            <Trigger Property="IsKeyboardFocused" Value="True"><Setter Property="Opacity" Value="1"/></Trigger>
           </Style.Triggers>
          </Style></Button.Style>
         </Button>
         <Button Tag="actions" Style="{StaticResource icon}" Content="&#xE712;" Width="30" Height="32" ToolTip="Действия с профилем" AutomationProperties.Name="Действия с профилем"/>
        </StackPanel>
       </Grid>
      </DataTemplate></ListBox.ItemTemplate>
     </ListBox>
     <StackPanel Grid.Row="1" Name="Blank" HorizontalAlignment="Center" VerticalAlignment="Center" IsHitTestVisible="False" AutomationProperties.LiveSetting="Polite">
      <TextBlock Name="BlankIcon" Text="&#xE895;" FontFamily="Segoe MDL2 Assets" HorizontalAlignment="Center" FontSize="22" Foreground="{DynamicResource AccentText}"/>
      <TextBlock Name="BlankTitle" Text="Загружаем профили…" FontWeight="SemiBold" HorizontalAlignment="Center" Margin="0,10,0,0"/>
      <TextBlock Name="BlankHint" Text="Проверяем данные профилей и открытые окна" Foreground="{DynamicResource Muted}" FontSize="13" HorizontalAlignment="Center" Margin="0,4,0,0"/>
     </StackPanel>
    </Grid>
   </Border>
   <DockPanel Grid.Row="2" Margin="2,8,0,0">
    <Button DockPanel.Dock="Right" Name="Refresh" ToolTip="Обновить лимиты · F5" AutomationProperties.Name="Обновить лимиты">
     <Button.Style><Style TargetType="Button" BasedOn="{StaticResource icon}">
      <Style.Triggers><Trigger Property="Tag" Value="busy">
       <Setter Property="Foreground" Value="{DynamicResource AccentText}"/><Setter Property="Background" Value="{DynamicResource AccentSoft}"/>
      </Trigger></Style.Triggers>
     </Style></Button.Style>
     <Path Name="RefreshGlyph" Width="18" Height="18" Stroke="{Binding Foreground, RelativeSource={RelativeSource AncestorType=Button}}" StrokeThickness="1.65" StrokeLineJoin="Round" StrokeStartLineCap="Round" StrokeEndLineCap="Round"
           Data="M 15.5,6 A 7,7 0 1 0 15.6,11 M 15.5,2 L 15.5,6 11.5,6" RenderTransformOrigin="0.5,0.5">
      <Path.RenderTransform><RotateTransform/></Path.RenderTransform>
     </Path>
    </Button>
    <TextBlock DockPanel.Dock="Right" Name="Sync" Style="{StaticResource muted}" Margin="12,0,3,0"/>
    <TextBlock Name="Note" Style="{StaticResource muted}" Text="Двойной щелчок — открыть профиль" ToolTip="{Binding Text, RelativeSource={RelativeSource Self}}"/>
   </DockPanel>
   </Grid>
   <Grid Name="AutoPane" Grid.Row="2" Visibility="Collapsed">
    <Grid.RowDefinitions><RowDefinition Height="Auto"/><RowDefinition/><RowDefinition Height="Auto"/></Grid.RowDefinitions>
    <DockPanel Margin="0,4,0,10">
     <Button DockPanel.Dock="Right" Name="AutoReload" Content="Обновить" Margin="8,0,0,0" Background="{DynamicResource Field}"/>
     <TextBlock Text="Применить к" Margin="0,0,12,0" VerticalAlignment="Center" FontWeight="SemiBold"/>
     <ComboBox Name="AutoTargets" MinHeight="34" IsTextSearchEnabled="True" TextSearch.TextPath="Label" ToolTip="Общие настройки либо конкретный чат" AutomationProperties.Name="Область настроек">
      <ComboBox.ItemTemplate><DataTemplate><TextBlock Text="{Binding Label}" TextTrimming="CharacterEllipsis" Foreground="{DynamicResource Text}"/></DataTemplate></ComboBox.ItemTemplate>
     </ComboBox>
    </DockPanel>
    <ScrollViewer Grid.Row="1" VerticalScrollBarVisibility="Auto" HorizontalScrollBarVisibility="Disabled">
     <StackPanel Name="AutoForm" IsEnabled="False">
      <Border Background="{DynamicResource Panel}" BorderThickness="1" BorderBrush="{DynamicResource Outline}" CornerRadius="14" Padding="15" Margin="0,0,6,12">
       <DockPanel LastChildFill="True">
        <Button Name="AutoPower" DockPanel.Dock="Right" Width="116" Height="40" Background="{DynamicResource Field}" BorderBrush="{DynamicResource Outline}" AutomationProperties.Name="Включить или выключить авторежим">
         <StackPanel Orientation="Horizontal">
          <Ellipse Name="AutoLamp" Fill="{DynamicResource Muted}" Width="9" Height="9" Margin="0,0,8,0"/>
          <TextBlock Name="AutoPowerLabel" Text="Выкл."/>
         </StackPanel>
        </Button>
        <StackPanel Margin="0,0,14,0">
         <TextBlock Name="AutoHeading" Text="Общий авторежим" FontSize="19" FontWeight="SemiBold"/>
         <TextBlock Name="AutoPolicyHint" FontSize="13" Foreground="{DynamicResource Muted}" TextWrapping="Wrap" Margin="0,5,0,0" Text="Новые чаты и чаты без собственных настроек. Индивидуальные настройки не изменяются."/>
         <TextBlock Name="AutoReadout" FontSize="12" Foreground="{DynamicResource AccentText}" Margin="0,8,0,0" TextWrapping="Wrap"/>
        </StackPanel>
       </DockPanel>
      </Border>
      <Expander Name="AutoAdvanced" Header="Приоритет и проверка лимитов" Foreground="{DynamicResource Text}" Padding="0,5" Margin="0,0,6,5">
       <StackPanel>
        <WrapPanel Margin="0,9,0,8">
         <StackPanel Margin="0,0,16,8"><TextBlock Text="После исчерпания" Style="{StaticResource muted}" Margin="0,0,0,4"/><ComboBox Name="AutoInterval" Width="200" MinHeight="32" AutomationProperties.Name="Период проверки"><ComboBoxItem Tag="5" Content="Ждать · каждые 5 минут"/><ComboBoxItem Tag="10" Content="Ждать · каждые 10 минут"/><ComboBoxItem Tag="0" Content="Один проход"/></ComboBox></StackPanel>
         <StackPanel Margin="0,0,16,8"><TextBlock Text="Порядок профилей" Style="{StaticResource muted}" Margin="0,0,0,4"/><ComboBox Name="AutoPriority" Width="214" MinHeight="32" AutomationProperties.Name="Приоритет"><ComboBoxItem Tag="auto" Content="Автоматический приоритет"/><ComboBoxItem Tag="five_hour" Content="Больше лимит 5 ч"/><ComboBoxItem Tag="week" Content="Больше недельный лимит"/><ComboBoxItem Tag="five_hour_reset" Content="Ближайший сброс 5 ч"/><ComboBoxItem Tag="week_reset" Content="Ближайший недельный сброс"/><ComboBoxItem Tag="manual" Content="Ручной порядок"/></ComboBox></StackPanel>
        </WrapPanel>
        <DockPanel Margin="0,0,0,8">
         <Button DockPanel.Dock="Right" Name="AutoMoveDown" Content="↓" ToolTip="Ниже" AutomationProperties.Name="Переместить профиль ниже"/>
         <Button DockPanel.Dock="Right" Name="AutoMoveUp" Content="↑" ToolTip="Выше" AutomationProperties.Name="Переместить профиль выше"/>
         <CheckBox Name="AutoAll" Content="Все доступные профили" Foreground="{DynamicResource Text}" VerticalAlignment="Center"/>
        </DockPanel>
        <Border BorderThickness="1" BorderBrush="{DynamicResource Outline}" Background="{DynamicResource Panel}" CornerRadius="12">
         <StackPanel>
         <Grid Margin="14,9,10,8">
          <Grid.ColumnDefinitions><ColumnDefinition Width="105"/><ColumnDefinition/><ColumnDefinition Width="122"/><ColumnDefinition Width="122"/></Grid.ColumnDefinitions>
          <TextBlock Text="Профиль" Style="{StaticResource muted}"/>
          <TextBlock Grid.Column="1" Text="Состояние" Style="{StaticResource muted}"/>
          <TextBlock Grid.Column="2" Text="5 часов  ·  сброс" Style="{StaticResource muted}"/>
          <TextBlock Grid.Column="3" Text="Неделя  ·  сброс" Style="{StaticResource muted}"/>
         </Grid>
         <ListBox Name="AutoProfiles" MaxHeight="270" BorderThickness="0" Background="Transparent" ScrollViewer.HorizontalScrollBarVisibility="Disabled">
          <ListBox.ItemTemplate><DataTemplate>
           <Grid>
            <Grid.ColumnDefinitions><ColumnDefinition Width="105"/><ColumnDefinition/><ColumnDefinition Width="122"/><ColumnDefinition Width="122"/></Grid.ColumnDefinitions>
            <CheckBox Content="{Binding Label}" IsEnabled="{Binding CanChoose}" IsChecked="{Binding Selected,Mode=TwoWay,UpdateSourceTrigger=PropertyChanged}" VerticalAlignment="Center" Foreground="{DynamicResource Text}" FontWeight="SemiBold"/>
            <StackPanel Orientation="Horizontal" VerticalAlignment="Center" Grid.Column="1">
             <Ellipse Fill="{Binding StatusTone}" Width="6" Height="6" Margin="0,0,8,0"/>
             <TextBlock Text="{Binding Status}" Style="{StaticResource muted}" Foreground="{Binding StatusTone}" FontSize="12"/>
            </StackPanel>
            <StackPanel Grid.Column="2" Orientation="Horizontal" VerticalAlignment="Center"><TextBlock Foreground="{DynamicResource Text}" Width="48" Text="{Binding Five}" FontWeight="SemiBold"/><TextBlock Text="{Binding FiveReset}" Style="{StaticResource muted}" FontSize="11"/></StackPanel>
            <StackPanel Grid.Column="3" Orientation="Horizontal" VerticalAlignment="Center"><TextBlock Foreground="{DynamicResource Text}" Width="48" Text="{Binding Week}" FontWeight="SemiBold"/><TextBlock Text="{Binding WeekReset}" Style="{StaticResource muted}" FontSize="11"/></StackPanel>
           </Grid>
          </DataTemplate></ListBox.ItemTemplate>
         </ListBox>
         </StackPanel>
        </Border>
       </StackPanel>
      </Expander>
      <TextBlock FontSize="12" Foreground="{DynamicResource Muted}" TextWrapping="Wrap" Margin="0,9,10,12" Text="При переходе выбранный профиль получит контекст чата. Подтвердите изменения только для аккаунтов, которым разрешено получать этот контекст."/>
     </StackPanel>
    </ScrollViewer>
    <DockPanel Grid.Row="2" Margin="0,8,0,0">
     <Button DockPanel.Dock="Right" Name="AutoSave" Content="Сохранить" Foreground="White" Background="{DynamicResource Primary}" IsEnabled="False"/>
     <Button DockPanel.Dock="Right" Name="AutoInherit" Content="Вернуть общие" Margin="0,0,8,0" IsEnabled="False" Visibility="Collapsed"/>
     <TextBlock Name="AutoNote" Text="Загружаем настройки…" TextWrapping="Wrap" Foreground="{DynamicResource Muted}" VerticalAlignment="Center" AutomationProperties.LiveSetting="Polite"/>
    </DockPanel>
   </Grid>
   <Grid Name="StatsPane" Grid.Row="2" Visibility="Collapsed">
    <Grid.RowDefinitions><RowDefinition Height="Auto"/><RowDefinition/></Grid.RowDefinitions>
    <DockPanel Margin="0,4,0,12">
     <Button DockPanel.Dock="Right" Name="StatsRefresh" Content="Обновить" Background="{DynamicResource Field}" Margin="8,0,0,0" AutomationProperties.Name="Обновить статистику"/>
     <StackPanel><StackPanel Orientation="Horizontal"><TextBlock Text="Активность аккаунтов" FontSize="20" FontWeight="SemiBold"/><TextBlock Name="StatsFootnote" Text="&#xE946;" FontFamily="Segoe MDL2 Assets" FontSize="14" Padding="8,4,4,2" VerticalAlignment="Center" Cursor="Help" Foreground="{DynamicResource Muted}" Focusable="True" AutomationProperties.Name="О статистике Codex" ToolTip="Профили → ⋯ → Подключить лимиты (Codex).&#x0a;После очистки показания остаются в архиве. Один аккаунт учитывается один раз."/></StackPanel><TextBlock Name="StatsStatus" Text="Загрузка подтверждённых данных…" Foreground="{DynamicResource Muted}" TextWrapping="Wrap" FontSize="12" Margin="0,3,0,0" AutomationProperties.LiveSetting="Polite"/></StackPanel>
    </DockPanel>
    <ScrollViewer Grid.Row="1" VerticalScrollBarVisibility="Auto" HorizontalScrollBarVisibility="Disabled">
     <StackPanel Margin="0,0,6,8">
      <Grid>
       <Grid.ColumnDefinitions><ColumnDefinition Width="1.42*"/><ColumnDefinition/><ColumnDefinition/></Grid.ColumnDefinitions>
       <Border BorderBrush="{DynamicResource Outline}" BorderThickness="1" CornerRadius="15" Margin="0,0,10,0" Padding="17,14">
        <Border.Background><LinearGradientBrush StartPoint="0,0" EndPoint="1,1"><GradientStop Color="{DynamicResource HeroColor}" Offset="0"/><GradientStop Color="{DynamicResource HeroEnd}" Offset="1"/></LinearGradientBrush></Border.Background>
        <StackPanel>
         <TextBlock Text="Токены за всё время" Foreground="{DynamicResource AccentText}" FontWeight="SemiBold" FontSize="13"/>
         <Viewbox StretchDirection="DownOnly" HorizontalAlignment="Left" Margin="0,6,0,4" MaxHeight="40"><TextBlock Name="StatsTokens" Text="—" FontSize="29" FontWeight="SemiBold"/></Viewbox>
         <TextBlock Name="StatsKnown" Text="Нет данных" Style="{StaticResource muted}" FontSize="12" TextWrapping="Wrap"/>
        </StackPanel>
       </Border>
       <Border Grid.Column="1" Background="{DynamicResource Panel}" BorderBrush="{DynamicResource Outline}" BorderThickness="1" CornerRadius="15" Margin="0,0,10,0" Padding="17,14">
        <StackPanel><TextBlock Text="Уникальные аккаунты" Style="{StaticResource muted}" FontSize="13"/><TextBlock Name="StatsAccounts" Text="—" FontSize="27" FontWeight="SemiBold" Margin="0,7,0,5"/><TextBlock Name="StatsCurrent" Text="Нет данных" Style="{StaticResource muted}" FontSize="12" TextWrapping="Wrap"/></StackPanel>
       </Border>
       <Border Grid.Column="2" Background="{DynamicResource Panel}" BorderBrush="{DynamicResource Outline}" BorderThickness="1" CornerRadius="15" Padding="17,14">
        <StackPanel><TextBlock Text="Дней подряд" Style="{StaticResource muted}" FontSize="13"/><TextBlock Name="StatsStreak" Text="—" FontSize="27" FontWeight="SemiBold" Margin="0,7,0,5"/><TextBlock Name="StatsStreakNote" Text="По подтверждённой активности" Style="{StaticResource muted}" FontSize="12" TextWrapping="Wrap"/></StackPanel>
       </Border>
      </Grid>
      <Border Background="{DynamicResource Panel}" BorderBrush="{DynamicResource Outline}" BorderThickness="1" CornerRadius="14" Padding="14" Margin="0,10,0,0">
       <StackPanel>
        <DockPanel Margin="0,0,0,14">
         <TextBlock DockPanel.Dock="Right" Name="StatsToday" Foreground="{DynamicResource Success}" FontSize="13" FontWeight="SemiBold"/>
         <TextBlock Text="Последние 365 дней" FontWeight="SemiBold"/>
        </DockPanel>
        <Grid MinWidth="600">
         <Grid.ColumnDefinitions><ColumnDefinition Width="25"/><ColumnDefinition/></Grid.ColumnDefinitions>
         <UniformGrid Rows="7" Grid.Column="0" Height="105" Margin="0,20,0,0">
          <TextBlock Text="Пн" Style="{StaticResource muted}" FontSize="10"/><Border/>
          <TextBlock Text="Ср" Style="{StaticResource muted}" FontSize="10"/><Border/>
          <TextBlock Text="Пт" Style="{StaticResource muted}" FontSize="10"/><Border/>
          <TextBlock Text="Вс" Style="{StaticResource muted}" FontSize="10"/>
         </UniformGrid>
         <StackPanel Grid.Column="1"><Grid Name="StatsMonths" Height="20"/><Grid Name="StatsHeatmap" Height="105"/></StackPanel>
        </Grid>
        <DockPanel Margin="0,8,0,0">
         <StackPanel Orientation="Horizontal" DockPanel.Dock="Right"><TextBlock Text="Меньше " Style="{StaticResource muted}"/><Border Width="11" Height="11" Background="{DynamicResource Track}" CornerRadius="2" Margin="1"/><Border Width="11" Height="11" Background="#31594E" CornerRadius="2" Margin="1"/><Border Width="11" Height="11" Background="#329978" CornerRadius="2" Margin="1"/><Border Width="11" Height="11" Background="#40CD9C" CornerRadius="2" Margin="1"/><TextBlock Text=" Больше" Style="{StaticResource muted}"/></StackPanel>
         <TextBlock Text="Контур — нет данных   ·   Полоска — неполные данные" Style="{StaticResource muted}" FontSize="11"/>
        </DockPanel>
       </StackPanel>
      </Border>
     </StackPanel>
    </ScrollViewer>
   </Grid>
  </Grid>
  <Grid Name="Options" Visibility="Collapsed" KeyboardNavigation.TabNavigation="Cycle">
   <Border Name="Outside" Background="{DynamicResource Scrim}"/>
   <Border CornerRadius="14" HorizontalAlignment="Right" VerticalAlignment="Top" Width="294" Padding="14" Margin="0,17,22,12" Background="{DynamicResource Panel}" BorderBrush="{DynamicResource Outline}" BorderThickness="1">
    <Border.Effect><DropShadowEffect BlurRadius="24" ShadowDepth="4" Color="#060914" Opacity="0.18"/></Border.Effect>
    <StackPanel>
     <DockPanel Margin="10,0,0,4"><Button DockPanel.Dock="Right" Name="Dismiss" Style="{StaticResource icon}" Content="&#xE711;" FontSize="12" ToolTip="Закрыть · Esc"/><TextBlock Text="Настройки" FontSize="17" FontWeight="SemiBold" VerticalAlignment="Center"/></DockPanel>
     <Button Name="Theme" Style="{StaticResource option}" HorizontalContentAlignment="Stretch" ToolTip="Переключить светлую и тёмную темы">
      <DockPanel><TextBlock Text="Тема"/><TextBlock Name="ThemeName" HorizontalAlignment="Right" Foreground="{DynamicResource AccentText}" FontWeight="SemiBold"/></DockPanel>
     </Button>
     <TextBlock Text="Режим запуска" Style="{StaticResource muted}" Margin="10,4,0,2"/>
     <Button Name="Mode" Style="{StaticResource option}" Background="{DynamicResource Field}">
      <Button.ContextMenu><ContextMenu><MenuItem Name="Smart" Header="Умный режим"/><MenuItem Name="Both" Header="Freehand + ChatGPT"/><MenuItem Name="Browser" Header="Только браузер"/></ContextMenu></Button.ContextMenu>
     </Button>
     <Button Style="{StaticResource option}" Name="Auto" Content="Приостановить автообновление" Margin="0,4,0,0" ToolTip="Каждые 60 секунд, пока открыто окно"/>
     <TextBlock Text="Число профилей · 1–500" Style="{StaticResource muted}" Margin="10,9,0,6"/>
     <DockPanel><Button Name="Apply" Content="Применить" Background="{DynamicResource AccentSoft}" Foreground="{DynamicResource AccentText}" DockPanel.Dock="Right" Margin="8,0,0,0"/><Border Background="{DynamicResource Field}" CornerRadius="8"><TextBox Name="Amount" MaxLength="3" Padding="10,6"/></Border></DockPanel>
     <Border Height="1" Background="{DynamicResource Line}" Margin="4,15,4,8"/>
     <Button Name="Batch" Content="Открыть настроенные" Style="{StaticResource option}"/>
     <Button Name="Terminal" Content="Терминал FH" Style="{StaticResource option}"/>
     <Button Name="StopAll" Content="Остановить все серверы" Style="{StaticResource option}" Foreground="{DynamicResource Danger}"/>
    </StackPanel>
   </Border>
  </Grid>
 </Grid>
</Window>
'@
$win = [Windows.Markup.XamlReader]::Load([Xml.XmlNodeReader]::new($layout))
$ui = @{}
foreach ($node in $layout.SelectNodes('//*[@Name]')) { $ui[$node.Name] = $win.FindName($node.Name) }
$script:AutoLimits = $true
$script:NextLimitsAt = [datetime]::UtcNow.AddSeconds(60)
$script:InitialCache = $true
$script:LimitsWarning = ''
$script:LimitsOutput = $null
$script:refreshProc = $null
$script:slots = @()
$script:profilePhase = 'loading'
$script:last = 0
$script:pendingReady = $false
$script:filter = 'All'
$script:stamp = 'Кэш'
$script:linkProcess = $null
$script:queue = [Collections.Queue]::new()
$script:batchAt = [datetime]::MaxValue
$names = [ordered]@{All='Все профили';Configured='Настроенные';Opened='Открытые окна';Servers='Активные серверы';Empty='Пустые'}
$script:actionSlot = 0
$script:rowMenu = $ui.Profiles.ContextMenu
$modes = @{smart='Умный режим';both='Freehand + ChatGPT';browser='Только браузер'}
$ui.Amount.Text = [string]$script:SlotCount

# Set resources in place: switching theme keeps filters, selection and workers alive.
function Update-TitleBar {
    try {
        $hwnd = [Windows.Interop.WindowInteropHelper]::new($win).Handle
        if (!$hwnd) { return }
        if (!('FHStudio.Frame' -as [type])) {
            Add-Type -Namespace FHStudio -Name Frame -ErrorAction Stop -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("dwmapi.dll")]
public static extern int DwmSetWindowAttribute(IntPtr hwnd, int attribute, ref int value, int size);
'@
        }
        $dark = [int]($script:Cfg.studio_theme -eq 'dark')
        if ([FHStudio.Frame]::DwmSetWindowAttribute($hwnd,20,[ref]$dark,4)) {
            [void][FHStudio.Frame]::DwmSetWindowAttribute($hwnd,19,[ref]$dark,4)
        }
    } catch { } # Older Windows builds may not support dark title bars.
}
function Set-StudioTheme([string]$Theme) {
    # First column is the default dark palette; second is the original light theme.
    $light = $Theme -eq 'light'
    $palette = @{
        Page='#10131A','#F7F8FA'; Panel='#191D27','#FFFFFF'; Popup='#202531','#FFFFFF'
        Text='#F0F3FC','#202633'; ControlText='#DFE4F3','#354154'; Muted='#A6B2C9','#627087'
        IconText='#BBC6DF','#576477'; Field='#2C3242','#F4F5F9'; Outline='#343D50','#DFE3EC'
        Line='#282F3E','#EFF1F5'; Hover='#242A39','#F6F7FC'; Selected='#2B3050','#F0F0FF'
        Track='#353E50','#E5E9F0'; Thumb='#56627D','#BCC5D6'; Scrim='#8005070C','#100F1932'
        Over='#19C0C7FF','#10545495'; Down='#30C0C7FF','#24545495'; Focus='#A79FFF','#786FE9'
        Primary='#6556E6','#5548DA'; AccentSoft='#37345D','#ECEAFD'; AccentText='#B6ADFF','#5141B5'
        Healthy='#3DD4A5','#15AD86'; Success='#63E1B8','#08775B'; Stale='#7F8CA6','#98A4B5'
        Caution='#F4B85B','#EB9A21'; Warning='#FFD088','#93560B'; Low='#FF718A','#E04D64'; Danger='#FF8DA1','#B42343'
    }
    foreach ($key in $palette.Keys) {
        $brush = [Windows.Media.Brush]($palette[$key][[int]$light])
        $brush.Freeze()
        $win.Resources[$key] = $brush
    }
    $win.Resources['HeroColor']=$win.Resources['AccentSoft'].Color
    $win.Resources['HeroEnd']=$win.Resources['Panel'].Color
    $script:Cfg.studio_theme = if ($light) { 'light' } else { 'dark' }
    $ui.ThemeName.Text = if ($light) { 'Светлая' } else { 'Тёмная' }
}
$win.Add_SourceInitialized({ Update-TitleBar })
Set-StudioTheme $script:Cfg.studio_theme
$ui.Theme.Add_Click({
    if ($script:Cfg.studio_theme -eq 'light') { Set-StudioTheme dark } else { Set-StudioTheme light }
    Update-TitleBar
    Show-StudioRows -Rebuild
    if ($script:statsData) { Show-Stats $script:statsData }
    foreach($r in $script:autoRows){$r.StatusTone=if($r.Ready){$win.Resources['Success']}else{$win.Resources['Muted']}}
    if($script:autoRows.Count){$ui.AutoProfiles.Items.Refresh()}
    Update-AutoForm
    Save-Config -Path $script:CfgFile -Cfg $script:Cfg
})

function New-StudioRow($s) {
    $lim = $s.Limits
    $info = Format-LimitsSummary $s
    $mismatch = $s.Email -and $lim.codex_email -and ([string]$s.Email).Trim() -ne ([string]$lim.codex_email).Trim()
    $reason = $info.Text -replace ' · R — повторить$', ' · F5 — повторить'
    $age = if ($lim.last_ok) {[DateTimeOffset]::UtcNow.ToUnixTimeSeconds() - [double]$lim.last_ok} else {3600}
    $recent = $lim.state -eq 'error' -and $age -ge 0 -and $age -lt 3600
    if ($recent) { $reason += " · кэш $([Math]::Floor($age / 60)) мин" }
    $stale = Test-QuotaDisplayStale $s
    $five = $week = $null
    $unusual = $false
    if (!$mismatch -and ($lim.state -eq 'ok' -or $recent)) {
        foreach ($w in $lim.windows) {
            if ($null -eq $w.remaining_percent) { continue }
            $v = [Math]::Max(0.0,[Math]::Min(100.0,[double]$w.remaining_percent))
            $pct = if ($v -gt 0 -and $v -lt 1) {'<1%'} elseif ($v -gt 99 -and $v -lt 100) {'>99%'} else {'{0:0}%' -f $v}
            $reset = Format-ResetLeft $w.resets_at
            $meter = [pscustomobject]@{
                Value=$v; Percent=$pct; Reset=$reset
                Tip = "$(Format-WindowLabel $w.minutes) · осталось $pct · сброс через $reset"
                Color = if ($stale) {$win.Resources['Stale']} elseif ($v -le 10) {$win.Resources['Low']} elseif ($v -le 25) {$win.Resources['Caution']} else {$win.Resources['Healthy']}
            }
            if ($recent) { $meter.Tip = $reason + "`n" + $meter.Tip }
            if ($w.minutes -eq 300 -and !$five) { $five = $meter }
            elseif ($w.minutes -eq 10080 -and !$week) { $week = $meter }
            else { $unusual = $true }
        }
    }
    $disabled = [bool]$s.Disabled
    $show = ($five -or $week) -and !$unusual
    $expiry = if ($s.SignedIn -or $s.Configured) {'Дата окончания недоступна'} else {'—'}
    if ($s.SubscriptionExpiresAt) {
        try {
            $date = [DateTimeOffset]::FromUnixTimeSeconds([long]$s.SubscriptionExpiresAt)
            $expiry = 'До ' + $date.LocalDateTime.ToString('dd.MM.yyyy')
        } catch {}
    }
    $login = if ($s.SignedIn) {'Выполнен вход'} elseif ($s.Configured) {'Профиль браузера'} else {'Не настроен'}
    $server = if ($s.Running) {'Сервер активен'} else {'Сервер выключен'}
    $account = if ($s.Email) {[string]$s.Email} elseif ($s.Configured) {"Профиль $($s.Slot)"} else {'Пустой профиль'}
    $notice = if ($mismatch) { 'Другая почта Codex' }
        elseif ($recent) { $reason }
        elseif ($lim.state -eq 'unlinked' -and $s.SignedIn) { 'Лимиты не подключены · ⋯' }
        elseif ($lim.state -eq 'signed_out') { 'Нужен повторный вход · ⋯' }
        elseif ($lim.state -eq 'pending') { 'Ожидание данных · F5' }
        elseif ($lim.state -eq 'banned') { 'Аккаунт заблокирован' }
        elseif (!$show -and $reason) { $reason }
        elseif ($show -and $stale) { 'Данные из кэша' } else { '' }
    $plan = if ($recent) { 'Сбой · ' + [Math]::Floor($age/60) + 'м' }
        elseif ($lim.plan -and $show -and $stale) { "~$($lim.plan)" }
        elseif ($lim.previous_plan -and $show) { "$($lim.previous_plan)→$($lim.plan)" }
        elseif ($s.SignedIn -and !$mismatch) { $lim.plan } else { '' }
    $status = if ($disabled) {'Выключен'} else { switch ($s.WindowState) {
        'open' {'Открыто'} 'starting' {'Запуск'} 'closed' { if ($s.Running) {'В фоне'} else {'Закрыто'} } default {'Неизвестно'}
    }}
    $dot = if ($disabled) {$win.Resources['Muted']} else { switch ($s.WindowState) {
        'open' {$win.Resources['Healthy']} 'starting' {$win.Resources['Caution']} 'closed' { if ($s.Running) {$win.Resources['AccentText']} else {$win.Resources['Muted']} } default {$win.Resources['Muted']}
    }}
    [pscustomobject]@{
        Source=$s; Id=$s.Slot; Account=$account; Plan=$plan; Expiry=$expiry
        Enabled=!$disabled; CanToggle=[bool]($s.Configured -and $s.ResetStamp); CanOpen=!$disabled
        ToggleTip=if ($disabled) {"Включить профиль #$($s.Slot)"} else {"Выключить профиль #$($s.Slot)"}
        PlanTone=if ($recent) {$win.Resources['Warning']} else {$win.Resources['Muted']}
        AccountColor=if ($s.Configured -or $s.SignedIn) {$win.Resources['Text']} else {$win.Resources['Muted']}
        Details=("$account · $login · $plan`n$expiry`n$notice").Trim()
        Status=$status; Dot=$dot; WindowInfo="$status · $server"
        Ink=if ($disabled) {$win.Resources['Muted']} elseif ($s.WindowState -eq 'open') {$win.Resources['Success']} elseif ($s.Running) {$win.Resources['AccentText']} else {$win.Resources['Muted']}
        Summary=$notice; Message=if (!$show) { if ($notice) {$notice} else {'—'} } else {''}
        ShowMessage=if ($show) {'Collapsed'} else {'Visible'}
        Quotas=if ($show) {'Visible'} else {'Collapsed'}; Five=$five; Week=$week
        Tone=if ($mismatch -or $info.Color -eq 'Red') {$win.Resources['Danger']} elseif ($info.Color -eq 'Yellow') {$win.Resources['Warning']} else {$win.Resources['Muted']}
    }
}
function Show-StudioRows([int]$SelectId, [switch]$Rebuild) {
    # An unknown count is not zero. Keep successful rows during background refreshes.
    $ready = $script:profilePhase -eq 'ready'
    $ui.Heading.Text = $names[$filter]
    $ui.Hint.Visibility = if ($ui.Search.Text) {'Collapsed'} else {'Visible'}
    $ui.Filter.IsEnabled = $ui.NewSlot.IsEnabled = $ui.Apply.IsEnabled = $ui.Batch.IsEnabled = $ready
    if (!$ready) {
        $ui.Found.Text = ''
        $ui.Blank.Visibility = 'Visible'
        $failed = $script:profilePhase -eq 'failed'
        $ui.BlankIcon.Text = if ($failed) { [char]0xE7BA } else { [char]0xE895 }
        $ui.BlankTitle.Text = if ($failed) { 'Не удалось загрузить профили' } else { 'Загружаем профили…' }
        $ui.BlankHint.Text = if ($failed) { 'Проверьте WSL и нажмите F5, чтобы повторить' } else { 'Проверяем данные профилей и открытые окна' }
        return
    }
    if (!$SelectId) { $SelectId = $ui.Profiles.SelectedItem.Source.Slot }
    if ($Rebuild) {
        $script:rows = @(foreach ($s in $slots) { New-StudioRow $s })
    }
    $term = $ui.Search.Text.Trim().TrimStart('#')
    $counts = @{All=$slots.Count;Configured=0;Opened=0;Servers=0;Empty=0}
    $idx = 0; $i = 0
    $items = @(foreach ($row in $rows) {
        $s = $row.Source
        $opened = $s.WindowState -in 'open','starting'
        if ($opened) { $counts.Opened++ }
        if ($s.Running) { $counts.Servers++ }
        $empty = !$s.Configured -and (Test-EmptySlot $s)
        if ($s.Configured) { $counts.Configured++ } elseif ($empty) { $counts.Empty++ }
        if (($filter -eq 'Opened' -and !$opened) -or ($filter -eq 'Servers' -and !$s.Running) -or
            ($filter -eq 'Configured' -and !$s.Configured) -or ($filter -eq 'Empty' -and !$empty)) { continue }
        if ($term -match '^\d+$') { if ([string]$s.Slot -ne $term) { continue } }
        elseif ($term -and $row.Account.IndexOf($term,[StringComparison]::OrdinalIgnoreCase) -lt 0) { continue }
        if ($s.Slot -eq $SelectId) { $idx = $i }
        $i++; $row
    })
    foreach ($option in $ui.Filter.ContextMenu.Items) {
        $key = $option.Tag
        $option.Header = "$($names[$key])   $($counts[$key])"
        $option.IsChecked = $key -eq $filter
    }
    if (!$i) {
        $ui.BlankIcon.Text = [char]0xE721
        $ui.BlankTitle.Text = if ($term) { 'Ничего не найдено' } else { 'Нет подходящих профилей' }
        $ui.BlankHint.Text = if ($term) { 'Измените запрос или нажмите Esc для сброса поиска' } else { 'Выберите другой фильтр' }
    }
    $ui.Found.Text = if ($term) {"$i из $($counts[$filter])"} else {[string]$i}
    $ui.Blank.Visibility = if ($i) {'Collapsed'} else {'Visible'}
    $ui.Profiles.ItemsSource = $items
    if ($rowMenu.IsOpen) { Update-RowMenu (Get-RowActionTarget) }
    if ($i) {
        $ui.Profiles.SelectedIndex = $idx
        if ($script:focusId -or $term) { $ui.Profiles.ScrollIntoView($items[$idx]) }
    }
}
function Set-StudioOptions([bool]$Visible) {
    $ui.Main.IsEnabled = !$Visible
    $ui.Options.Visibility = if ($Visible) {'Visible'} else {'Collapsed'}
    if ($Visible) {
        $ui.Amount.Text = [string]$script:SlotCount
        [void]$ui.Mode.Focus()
    } else { [void]$ui.Settings.Focus() }
}
function Update-RowMenu($target) {
    $rowMenu.Items[0].IsEnabled = [bool]($target -and !$target.Disabled)
    $canLink = (Test-CanLinkLimits $target) -and !$linkProcess -and !$target.Disabled
    $link = $rowMenu.Items[1]
    $link.IsEnabled = $canLink
    $link.Visibility = if ($canLink) { 'Visible' } else { 'Collapsed' }
    $link.Header = if ($target.Limits.state -eq 'signed_out') { 'Повторить вход для лимитов' } else { 'Подключить лимиты' }
    $rowMenu.Items[3].IsEnabled = [bool]$target.Running
    $canClear = $target -and !(Test-EmptySlot $target) -and $target.ResetStamp
    $rowMenu.Items[4].Visibility = if ($canClear) { 'Visible' } else { 'Collapsed' }
    $rowMenu.Items[4].IsEnabled = [bool]$canClear
}
function Open-RowMenu($row, $anchor) {
    if (!$row) { return }
    $script:actionSlot = [int]$row.Source.Slot
    Update-RowMenu $row.Source
    $rowMenu.PlacementTarget = $anchor
    $rowMenu.Placement = 'Bottom'
    $rowMenu.IsOpen = $true
}
function Get-RowActionTarget {
    # A background refresh may reorder a filtered list while its menu is open.
    return $slots | Where-Object { $_.Slot -eq $script:actionSlot } | Select-Object -First 1
}
# The same WPF animation spans cache lookup and the network check, including F5 and auto.
function Update-RefreshIndicator {
    $active = $refreshProc -or ($jobPS -and $operationName -in 'opening','manual','resize')
    if ($active -eq ($ui.Refresh.Tag -eq 'busy')) { return }
    $rotation = $ui.RefreshGlyph.RenderTransform
    $anim = $null
    if ($active) {
        $ui.Refresh.Tag = 'busy'
        $ui.Refresh.ToolTip = 'Идёт обновление лимитов…'
        $anim = [Windows.Media.Animation.DoubleAnimation]::new(0,360,[Windows.Duration]::new([TimeSpan]::FromMilliseconds(950)))
        $anim.RepeatBehavior = [Windows.Media.Animation.RepeatBehavior]::Forever
    } else {
        $ui.Refresh.Tag = $null
        $ui.Refresh.ToolTip = 'Обновить лимиты · F5'
    }
    $rotation.BeginAnimation([Windows.Media.RotateTransform]::AngleProperty,$anim)
}
function Request-Refresh {
    if (!$refreshProc -and !(Test-Busy)) { Invoke-StudioWork manual }
}
function Stop-Refresh {
    Stop-BackgroundProcess $script:refreshProc
    $script:refreshProc = $script:LimitsOutput = $null
    Update-RefreshIndicator
}
function Start-Refresh([string]$Kind) {
    if ($refreshProc -or $linkProcess) { return }
    $script:NextLimitsAt = [datetime]::UtcNow.AddSeconds(60)
    if (Has-LinkedLimits $slots) {
        $script:refreshProc = Start-BackgroundLimitsRefresh -Count $script:SlotCount -Automatic:($Kind -eq 'auto') -Opening:($Kind -eq 'opening')
    } else { $script:LimitsWarning = 'Лимиты не подключены' }
    Update-RefreshIndicator
}

# Keep synchronous WSL calls, including the delay in Open-Slot, off the dispatcher.
# Only one operation runs at a time; the UI consumes the startup maps on completion.
$script:jobPS = $null
$worker = {
    param($file,$cfgPath,$operation,$target,$modeName,$count,$windowsMap,$serversMap)
    . $file -ConfigPath $cfgPath -LibraryOnly
    $script:SlotCount = $count
    $script:StartingSlots = $windowsMap
    $script:StartingServers = $serversMap
    $message = ''
    $expanded = $false
    switch ($operation) {
        empty {
            # The browser or a second Studio can have filled this slot since the last refresh.
            $wanted = [Math]::Max([int]$target,[int]$count)
            $item = Get-SlotsState -Count $wanted -CacheOnly | Where-Object Slot -eq $target | Select-Object -First 1
            if (!(Test-EmptySlot $item)) {
                $message = "Профиль #$target не подтверждён как пустой. Обновите список."
                break
            }
            if ($wanted -gt $count) {
                $expanded = $true
                $count = $wanted
                Sync-WslSlotCount -Distro $WslDistro -Count $count
            }
            $message = Open-Slot -Slot $target -Mode $modeName -AlreadyRunning $false -SignedIn $false
        }
        open { if ($target.Disabled) { throw 'Профиль выключен' }; $message = Open-Slot -Slot $target.Slot -Mode $modeName -AlreadyRunning $target.Running -SignedIn $target.SignedIn }
        enable {
            if (!(Set-FhProfileEnabled -Slot $target.Slot -Enabled $target.Enabled -ExpectedStamp $target.Stamp)) { throw 'Профиль изменился или не удалось сохранить состояние' }
            $message = if ($target.Enabled) {"Профиль #$($target.Slot) включён"} else {"Профиль #$($target.Slot) выключен"}
        }
        reset { $message = Reset-MenuProfile $target }
        stop {
            Stop-FreehandSlot -Target $target
            if ($LASTEXITCODE) { throw 'fh-stop' }
            if ($target -eq 'all') { $windowsMap.Clear(); $serversMap.Clear() }
            else { $windowsMap.Remove([int]$target); $serversMap.Remove([int]$target) }
            $message = 'Серверы остановлены: ' + $target
        }
        resize { Sync-WslSlotCount -Distro $WslDistro -Count $count }
    }
    $data = @(Get-SlotsState -Count $count -CacheOnly)
    [pscustomobject]@{Data=$data; Expanded=$expanded; Message=$message; Recheck=$script:RecheckServersAt; Count=$script:SlotCount}
}
function Invoke-StudioWork($operation, $target) {
    if ($jobPS) { return }
    if ($operation -notin 'cache','manual','opening') { $script:pendingReady = $false }
    if ($script:profilePhase -eq 'failed') {
        $script:profilePhase = 'loading'
        Show-StudioRows
    }
    $script:operationName = $operation
    $script:jobPS = [PowerShell]::Create()
    [void]$jobPS.AddScript($worker.ToString()).AddArgument($managerFile).AddArgument($script:CfgFile).AddArgument($operation).AddArgument($target).AddArgument($script:Cfg.default_mode).AddArgument($script:SlotCount).AddArgument($script:StartingSlots).AddArgument($script:StartingServers)
    $script:pending = $jobPS.BeginInvoke()
    $ui.Sync.Text = if ($operation -eq 'reset') { 'Очистка профиля…' } else { 'Обновление статусов…' }
    Update-RefreshIndicator
}
function Complete-StudioWork {
    try {
        $result = $jobPS.EndInvoke($pending)[-1]
        if (!$result.Data) { throw 'Нет данных FH Menu' }
        $script:slots = @($result.Data)
        $script:SlotCount = $result.Count
        if ($result.Expanded) {
            $script:Cfg.slot_count = $script:SlotCount
            $ui.Amount.Text = [string]$script:SlotCount
            Save-Config -Path $script:CfgFile -Cfg $script:Cfg
        }
        $script:RecheckServersAt = $result.Recheck
        if ($script:profilePhase -ne 'ready') {
            $script:profilePhase = 'ready'
            $ui.Note.Text = 'Двойной щелчок — открыть профиль'
        }
        if ($result.Message) { $ui.Note.Text = $result.Message }
        Show-StudioRows -Rebuild -SelectId $script:focusId
        $script:focusId = 0
        if ($operationName -in 'manual','opening','resize') { Start-Refresh $operationName }
        $script:batchAt = [datetime]::UtcNow.AddSeconds(3)
    } catch {
        $script:pendingReady=$false
        if ($script:profilePhase -ne 'ready') {
            $script:profilePhase = 'failed'
            Show-StudioRows
        }
        $ui.Note.Text = 'Ошибка FH Menu. Проверьте WSL в терминале.'
        $queue.Clear()
        $script:RecheckServersAt = [datetime]::MaxValue
    } finally { $jobPS.Dispose(); $script:jobPS = $null; Update-RefreshIndicator }
}
function Test-Busy {
    if ($jobPS -or $linkProcess) { $ui.Note.Text = 'Дождитесь завершения операции.'; return $true }
    return $false
}
function Open-StudioSlot($item) {
    if (!$item -or (Test-Busy)) { return }
    if ($item.Disabled) { $ui.Note.Text = "Профиль #$($item.Slot) выключен"; return }
    $script:last = $script:focusId = [int]$item.Slot
    $ui.Note.Text = "Запуск профиля #$last…"
    Invoke-StudioWork open $item
}
function Invoke-Quick([switch]$EmptySlot) {
    if (!$EmptySlot -and ($refreshProc -or ($jobPS -and $operationName -in 'manual','opening'))) {
        $script:pendingReady = !$script:pendingReady
        $ui.Note.Text = if ($script:pendingReady) {'Сначала проверю лимиты, потом открою профиль. Esc — отмена.'} else {'Быстрый запуск отменён.'}
        return
    }
    if (Test-Busy) { return }
    if (!$EmptySlot -and ($script:InitialCache -or $script:LimitsWarning)) {
        $ui.Note.Text = 'Свежие лимиты не подтверждены. Нажмите «Обновить» или откройте профиль вручную.'
        return
    }
    [void](Update-ProfileWindows $slots (Get-ProfileWindows))
    if ($EmptySlot) {
        $item = $slots | Where-Object { Test-EmptySlot $_ } | Select-Object -First 1
        if ($item) { $id = [int]$item.Slot }
        elseif (!$slots.Count -or @($slots | Where-Object { !$_.Limits.state }).Count) {
            $ui.Note.Text = 'Не удалось проверить свободные профили. Нажмите F5.'; return
        } elseif ($script:SlotCount -ge 500) {
            $ui.Note.Text = 'Свободных профилей нет. Достигнут предел 500.'; return
        } else {
            $id = $script:SlotCount + 1
            if (!(Confirm-Studio "Свободных профилей нет. Добавить пустой профиль #$id и открыть его?")) { return }
            if (Test-Busy) { return }
        }
        $script:filter = 'All'; $ui.Search.Clear()
        $script:last = $script:focusId = $id
        $ui.Note.Text = "Открываю пустой профиль #$id…"
        Invoke-StudioWork empty $id
        return
    }
    $item = Get-NextReadySlot -Slots $slots -After $last
    if (!$item) {
        $ui.Note.Text = 'Нет свободного профиля с подтверждённым остатком больше 10% по всем доступным лимитам.'
        return
    }
    $script:filter = 'All'; $ui.Search.Clear()
    Open-StudioSlot $item
}
function Confirm-Studio($question) {
    return [Windows.MessageBox]::Show($win,$question,'Freehand Studio','YesNo','Warning','No') -eq 'Yes'
}
function Request-ProfileReset($item) {
    if (!$item -or (Test-Busy) -or (Test-EmptySlot $item)) { return }
    $id = [int]$item.Slot
    if ($item.Running -or $item.WindowState -ne 'closed') {
        $ui.Note.Text = "Сначала закройте окно #$id и выберите «⋯ → Остановить сервер»."
        return
    }
    if (@($slots | Where-Object { $_.WindowState -in 'open','starting' }).Count) {
        $ui.Note.Text = 'Закройте окна браузера FH Menu. Останавливать остальные серверы не нужно.'
        return
    }
    if ($refreshProc -or $queue.Count) {
        $ui.Note.Text = 'Дождитесь окончания проверки лимитов и запуска профилей.'
        return
    }
    $account = if ($item.Email) { " · $($item.Email)" } else { '' }
    $question = "Очистить профиль #$id${account}?`n`nБудут удалены входы Freehand и Codex, настройки, личные чаты, данные помощников и весь профиль браузера #$id (включая пароли, историю и закладки).`n`nДругие профили останутся. В режиме Shared новый аккаунт также увидит общие чаты. Отменить удаление нельзя."
    # The nested modal dispatcher must not start a queued launch or a refresh.
    $runningTimer = $timer.IsEnabled
    $timer.Stop()
    try {
        if (!(Confirm-Studio $question)) { return }
        $script:pendingReady = $false
        $script:filter = 'All'; $ui.Search.Clear()
        $script:focusId = $id
        $ui.Note.Text = "Очищаю профиль #$id…"
        Invoke-StudioWork reset $item
    } finally { if ($runningTimer) { $timer.Start() } }
}
function Request-Stop($target) {
    if (Test-Busy) { return }
    $what = if ($target -eq 'all') {'все серверы'} else {"сервер #$target"}
    if (Confirm-Studio "Остановить $what Freehand? Текущие задачи могут прерваться.") {
        $queue.Clear(); Invoke-StudioWork stop $target
    }
}
function Start-StudioConsole([int]$LinkId) {
    $file = $managerFile.Replace("'","''")
    $cfgPath = $script:CfgFile.Replace("'","''")
    $cmd = "& '$file' -ConfigPath '$cfgPath'"
    if ($LinkId) {
        if (Test-Busy) { return }
        Stop-Refresh
        $cmd = ". '$file' -ConfigPath '$cfgPath' -LibraryOnly; Link-SlotLimits -Slot $LinkId; exit `$LASTEXITCODE"
    }
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($cmd))
    $proc = Start-Process "$PSHOME\powershell.exe" -ArgumentList "-NoProfile -ExecutionPolicy Bypass -EncodedCommand $encoded" -PassThru -ErrorAction Stop
    if ($LinkId) { $script:linkProcess = $proc } else { $proc.Dispose() }
}
# Independent background requests keep launching profiles and editing settings
# responsive while usage is refreshed. No provider calls on the dispatcher.
$script:studioTab='profiles'
$script:featureJobs=@{}
$script:statsNext=[datetime]::MinValue
$script:statsData=$null
$script:statsError=''
$script:autoData=$null
$script:autoNext=[datetime]::MinValue
$script:autoRows=@()
$script:autoDirty=$false
$script:autoPainting=$false
$script:autoEnabled=$false
$script:autoTargetId=''
$featureWorker={
    param($distro,$feature,$operation,$sid,$body,$count)
    $ErrorActionPreference='Stop'
    function Call-LocalTool($tool,$argsLine,$payload=''){
        if($distro -notmatch '^[A-Za-z0-9_. -]+$'){throw 'Неподдерживаемое имя WSL'}
        $name=if($distro -match '\s'){'"'+$distro+'"'}else{$distro}
        $psi=[Diagnostics.ProcessStartInfo]::new()
        $psi.FileName='wsl.exe'
        $psi.Arguments="-d $name -- sh -c `"exec `$HOME/.local/bin/$tool $argsLine`""
        $psi.UseShellExecute=$false;$psi.CreateNoWindow=$true
        $psi.RedirectStandardOutput=$psi.RedirectStandardError=$psi.RedirectStandardInput=$true
        $psi.StandardOutputEncoding=$psi.StandardErrorEncoding=[Text.Encoding]::UTF8
        $p=[Diagnostics.Process]::new();$p.StartInfo=$psi;$started=$false
        try{
            $started=$p.Start()
            if(!$started){throw 'Не запущено'}
            $out=$p.StandardOutput.ReadToEndAsync();$err=$p.StandardError.ReadToEndAsync()
            if($payload){$bytes=[Text.Encoding]::UTF8.GetBytes($payload);$p.StandardInput.BaseStream.Write($bytes,0,$bytes.Length)}
            $p.StandardInput.Close()
            if(!$p.WaitForExit(60000) -or $p.ExitCode -ne 0 -or !$out.Wait(3000) -or !$err.Wait(3000)){throw 'Локальный запрос не завершён'}
            $out.Result | ConvertFrom-Json -ErrorAction Stop
        }finally{if($started -and !$p.HasExited){try{$p.Kill()}catch{}};$p.Dispose()}
    }
    if($feature -eq 'stats'){
        if($operation -notin 'get','refresh' -or [int]$count -notin (1..500)){throw 'Неверный запрос'}
        $argsLine=if($operation -eq 'refresh'){"--json --refresh --count $([int]$count)"}else{'--json'}
        return (Call-LocalTool 'fh-usage-stats' $argsLine)
    }
    if($feature -ne 'auto'){throw 'Неверная операция'}
    switch($operation){
        'get' {}
        'set' {[void](Call-LocalTool 'fh-auto-settings' 'set' $body)}
        {$_ -in 'chat-set','chat-inherit'}{
            if($sid -notmatch '^[a-zA-Z0-9_-]{1,128}$'){throw 'Неверный идентификатор чата'}
            [void](Call-LocalTool 'fh-auto-settings' "$operation $sid" $body)
        }
        default{throw 'Неверная операция'}
    }
    [pscustomobject]@{Global=(Call-LocalTool 'fh-auto-settings' 'get');Chats=(Call-LocalTool 'fh-auto-settings' 'chats').chats}
}
function Start-StudioFeature([string]$Feature,[string]$Operation='get',[string]$Sid='',$Body=$null){
    if($script:featureJobs.ContainsKey($Feature)){return}
    $json=if($null -ne $Body){$Body|ConvertTo-Json -Depth 8 -Compress}else{''}
    $ps=[PowerShell]::Create()
    try{
        [void]$ps.AddScript($featureWorker.ToString()).AddArgument([string]$WslDistro).AddArgument($Feature).AddArgument($Operation).AddArgument($Sid).AddArgument([string]$json).AddArgument([int]$script:SlotCount)
        $script:featureJobs[$Feature]=@{PS=$ps;Pending=$ps.BeginInvoke();Operation=$Operation}
    }catch{$ps.Dispose();throw}
    if($Feature -eq 'stats'){
        if($Operation -eq 'refresh'){$script:statsNext=[datetime]::UtcNow.AddMinutes(5)}
        $ui.StatsRefresh.IsEnabled=$false
        $ui.StatsStatus.Text='Обновляем подтверждённую историю…'
    }else{
        $ui.AutoReload.IsEnabled=$ui.AutoTargets.IsEnabled=$ui.AutoForm.IsEnabled=$ui.AutoSave.IsEnabled=$ui.AutoInherit.IsEnabled=$false
        $script:autoNext=[datetime]::UtcNow.AddSeconds(15)
        $ui.AutoNote.Text=if($Operation -eq 'get'){'Загрузка настроек…'}else{'Сохраняем…'}
        Update-AutoForm
    }
}
function Update-StudioFeatures{
    foreach($feature in @($script:featureJobs.Keys)){
        $task=$script:featureJobs[$feature]
        if(!$task.Pending.IsCompleted){continue}
        try{
            $result=$task.PS.EndInvoke($task.Pending)[-1]
            if(!$result -or $task.PS.HadErrors){throw 'Нет подтверждённого ответа'}
            if($feature -eq 'stats'){
                if($result.schema -ne 1 -or $result.timezone -ne 'UTC' -or @($result.days).Count -ne 365){throw 'Неподдерживаемые данные'}
                $script:statsData=$result;$script:statsError='';Show-Stats $result
            }else{
                if(!$result.Global -or $null -eq $result.Global.enabled){throw 'Нет настроек'}
                Set-AutoData $result
                $ui.AutoNote.Text=if($task.Operation -eq 'get'){'Настройки актуальны.'}else{'Настройки сохранены.'}
            }
        }catch{
            if($feature -eq 'stats'){
                $script:statsError=if($script:statsData){'Не удалось обновить · показана сохранённая история'}else{'Статистика пока недоступна · повторите позже'}
                $ui.StatsStatus.Text=$script:statsError
            }else{
                $ui.AutoNote.Text='Нет подтверждения. Обновите настройки перед повторной попыткой.'
                $script:autoData=$null;$ui.AutoForm.IsEnabled=$false
            }
        }finally{
            $task.PS.Dispose();$script:featureJobs.Remove($feature)
            if($feature -eq 'stats'){$ui.StatsRefresh.IsEnabled=$true}
            else{$ui.AutoReload.IsEnabled=$true;$ui.AutoTargets.IsEnabled=[bool]$script:autoData;Update-AutoForm}
        }
    }
    if([datetime]::UtcNow -ge $script:statsNext -and !$script:featureJobs.ContainsKey('stats')){Start-StudioFeature stats refresh}
    if($script:studioTab -eq 'auto' -and !$script:autoDirty -and !$script:featureJobs.ContainsKey('auto') -and [datetime]::UtcNow -ge $script:autoNext){Start-StudioFeature auto get}
}
function Select-StudioTab([string]$Tab){
    $script:studioTab=$Tab
    foreach($key in 'Profiles','Auto','Stats'){
        $active=$key.ToLowerInvariant() -eq $Tab
        $ui["${key}Pane"].Visibility=if($active){'Visible'}else{'Collapsed'}
        $ui["Tab$key"].SetResourceReference([Windows.Controls.Control]::BackgroundProperty,$(if($active){'AccentSoft'}else{'Page'}))
        $ui["Tab$key"].SetResourceReference([Windows.Controls.Control]::ForegroundProperty,$(if($active){'AccentText'}else{'Muted'}))
    }
    $ui.Quick.Visibility=if($Tab -eq 'profiles'){'Visible'}else{'Collapsed'}
    if($Tab -eq 'auto' -and (!$script:autoData -or (!$script:autoDirty -and [datetime]::UtcNow -ge $script:autoNext))){Start-StudioFeature auto get}
    if($Tab -eq 'stats' -and !$script:statsData -and !$script:featureJobs.ContainsKey('stats')){Start-StudioFeature stats get}
}
function Format-UsageNumber($n){
    if($null -eq $n){return '—'}
    ([long]$n).ToString('N0',[Globalization.CultureInfo]::GetCultureInfo('ru-RU'))
}
function Show-Stats($data){
    if(!$data){return}
    $known=Format-UsageNumber $data.lifetime_tokens
    $ui.StatsTokens.Text=$known
    $ui.StatsKnown.Text="Счётчики: $($data.accounts_with_usage) из $($data.accounts)"
    if($data.partial){$ui.StatsKnown.Text+=' · частично'}
    $ui.StatsAccounts.Text=Format-UsageNumber $data.accounts
    $archived=[Math]::Max(0,[int]$data.accounts-[int]$data.current_accounts)
    $ui.StatsCurrent.Text="В профилях: $($data.current_accounts) · В архиве: $archived"
    $ui.StatsCurrent.ToolTip='Архив — аккаунты вне текущих профилей. Последние известные счётчики входят в итог.'
    $ui.StatsStreak.Text=Format-UsageNumber $data.streak
    $ui.StatsStreakNote.Text=if($data.streak_partial){'Серия по сохранённым данным'}elseif($data.streak_source -eq 'provider'){'Серия по данным аккаунта'}else{'По подтверждённой активности'}
    $parts=@('Данные Codex')
    if($data.partial){$parts+='История неполная'}
    if($data.stale){$parts+='Есть устаревшие данные'}
    $parts+="Свежих: $($data.fresh_accounts)"
    if($data.last_seen){try{$parts+='Проверка: '+[DateTimeOffset]::FromUnixTimeSeconds([long]$data.last_seen).LocalDateTime.ToString('dd.MM.yyyy HH:mm')}catch{}}
    else{$parts+='Нет подтверждённого получения'}
    $ui.StatsStatus.Text=if($script:statsError){$script:statsError+' · '+($parts -join ' · ')}else{$parts -join ' · '}
    $months=$ui.StatsMonths
    $months.Children.Clear();$months.ColumnDefinitions.Clear()
    $ui.StatsToday.Text='Сегодня · нет данных'
    $grid=$ui.StatsHeatmap
    $grid.Children.Clear();$grid.RowDefinitions.Clear();$grid.ColumnDefinitions.Clear()
    $days=@($data.days|Sort-Object date)
    if(!$days.Count){return}
    try{$first=[datetime]::ParseExact($days[0].date,'yyyy-MM-dd',[Globalization.CultureInfo]::InvariantCulture)}catch{return}
    $offset=([int]$first.DayOfWeek+6)%7
    $weeks=[int][Math]::Ceiling(($days.Count+$offset)/7.0)
    for($i=0;$i -lt 7;$i++){$grid.RowDefinitions.Add([Windows.Controls.RowDefinition]::new())}
    $today=$days[-1]
    if($null -ne $today.tokens){
        $ui.StatsToday.Text="Сегодня · $(Format-UsageNumber $today.tokens) токенов"
        if($today.partial){$ui.StatsToday.Text+=' · частично'}
    }
    for($i=0;$i -lt $weeks;$i++){
        $grid.ColumnDefinitions.Add([Windows.Controls.ColumnDefinition]::new())
        $months.ColumnDefinitions.Add([Windows.Controls.ColumnDefinition]::new())
    }
    $monthNames='Янв','Фев','Мар','Апр','Май','Июн','Июл','Авг','Сен','Окт','Ноя','Дек'
    for($dt=$first.AddDays(1-$first.Day);$dt -le $first.AddDays($days.Count-1);$dt=$dt.AddMonths(1)){
        $col=[int][Math]::Floor((($dt-$first).Days+$offset)/7.0)
        if($col -lt 0 -or $col -gt $weeks-3){continue}
        $label=[Windows.Controls.TextBlock]::new();$label.Text=$monthNames[$dt.Month-1]
        $label.Foreground=$win.Resources['Muted'];$label.FontSize=11
        [Windows.Controls.Grid]::SetColumn($label,$col);[Windows.Controls.Grid]::SetColumnSpan($label,3)
        [void]$months.Children.Add($label)
    }
    $max=1.0;foreach($day in $days){if($null -ne $day.tokens){$max=[Math]::Max($max,[double]$day.tokens)}}
    for($i=0;$i -lt $days.Count;$i++){
        $day=$days[$i];$tile=[Windows.Controls.Border]::new()
        $tile.CornerRadius=[Windows.CornerRadius]::new(2);$tile.Margin=[Windows.Thickness]::new(1)
        if($null -eq $day.tokens){
            $tile.Background=$win.Resources['Page'];$tile.BorderBrush=$win.Resources['Outline'];$tile.BorderThickness=[Windows.Thickness]::new(1);$value='нет сведений'
        }else{
            $tokens=[long]$day.tokens
            if($tokens -eq 0){$tile.Background=$win.Resources['Track']}
            else{
                $ratio=[Math]::Log(1.0+$tokens)/[Math]::Log(1.0+$max)
                $shade=[Math]::Max(0,[Math]::Min(3,[int][Math]::Ceiling(4*$ratio)-1))
                $tile.Background=[Windows.Media.Brush](@('#31594E','#28785D','#329978','#40CD9C')[$shade])
            }
            $value="$(Format-UsageNumber $tokens) токенов"
        }
        if($day.partial){$value+=' · неполные данные'}
        if($day.cached_accounts){$value+=' · сохранённые данные'}
        if($null -ne $day.tokens -and ($day.partial -or $day.cached_accounts)){
            $tile.BorderBrush=$win.Resources['Caution'];$tile.BorderThickness=[Windows.Thickness]::new(0,0,0,2)
        }
        $tile.ToolTip="$($day.date) UTC · $value"
        [Windows.Automation.AutomationProperties]::SetName($tile,[string]$tile.ToolTip)
        [Windows.Controls.Grid]::SetColumn($tile,[int][Math]::Floor(($i+$offset)/7.0));[Windows.Controls.Grid]::SetRow($tile,($i+$offset)%7)
        [void]$grid.Children.Add($tile)
    }
}
function Set-AutoData($data){
    $old=$script:autoTargetId;$priorConfirmed=$script:autoConfirmed;$script:autoData=$data;$script:autoPainting=$true
    try{
        $targets=@([pscustomobject]@{Id='';Label='Общие настройки · Studio';Policy=$data.Global})
        $targets+=@(foreach($chat in @($data.Chats)){
            if(!$chat.id){continue}
            $label=if($chat.title){[string]$chat.title}else{[string]$chat.id}
            $label+=' · '+$(if($chat.source -eq 'chat'){'свои'}else{'общие'})
            [pscustomobject]@{Id=[string]$chat.id;Label=$label;Policy=$chat}
        })
        $ui.AutoTargets.ItemsSource=$targets
        $idx=0;for($i=0;$i -lt $targets.Count;$i++){if($targets[$i].Id -eq $old){$idx=$i;break}}
        $ui.AutoTargets.SelectedIndex=$idx
    }finally{$script:autoPainting=$false}
    Load-AutoDraft
    if($script:autoConfirmed -and !$priorConfirmed -and [Windows.SystemParameters]::ClientAreaAnimation){
        $anim=[Windows.Media.Animation.DoubleAnimation]::new(0.45,1.0,[Windows.Duration]::new([TimeSpan]::FromMilliseconds(220)))
        $anim.FillBehavior=[Windows.Media.Animation.FillBehavior]::Stop
        $ui.AutoLamp.BeginAnimation([Windows.UIElement]::OpacityProperty,$anim)
    }
}
function Set-AutoCombo($combo,[string]$value){
    foreach($item in $combo.Items){if([string]$item.Tag -eq $value){$combo.SelectedItem=$item;return}}
    $combo.SelectedIndex=0
}
function Sort-AutoRows {
    $mode=[string]$ui.AutoPriority.SelectedItem.Tag
    if(!$mode -or !$script:autoRows.Count){return}
    if($mode -eq 'manual'){
        $script:autoRows=@($script:autoRows|Where-Object Owner)+@($script:autoRows|Where-Object {!$_.Owner})
        return
    }
    # Rank comes from the same cached snapshot as limits. A global draft has
    # no owner. In a live chat the owner stays separate from the reserves.
    $script:autoRows=@($script:autoRows | Sort-Object -Property @{Expression={
        if($_.Owner){-1}
        elseif($null -ne $_.Ranks.$mode){[int]$_.Ranks.$mode}
        else{[int]::MaxValue}
    }},N)
}
function Get-AutoCounter($value){
    if($null -eq $value){return '—'}
    return ('{0:0.#}%' -f [double]$value)
}
function Get-AutoReset($stamp){
    if(!$stamp){return ''}
    if([double]$stamp -le [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()){return 'проверка'}
    if([double]$stamp -gt [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()+2147483647){return ''}
    Format-ResetLeft $stamp
}
function Load-AutoDraft{
    if(!$script:autoData -or !$ui.AutoTargets.SelectedItem){return}
    $script:autoPainting=$true
    try{
        $target=$ui.AutoTargets.SelectedItem;$script:autoTargetId=[string]$target.Id
        $policy=$target.Policy;$global=$script:autoData.Global
        $fromGlobal=!$script:autoTargetId -or $policy.source -eq 'global'
        # Inherit the exact stored policy even while disabled. Initial all/5
        # comes from the backend, not a UI reset every time a chat is OFF.
        $effective=if($fromGlobal){$global}else{$policy}
        $script:autoEnabled=if($fromGlobal){[bool]$global.enabled}else{$policy.mode -eq 'auto'}
        $script:autoConfirmed=$script:autoEnabled;$script:autoDirty=$false
        Set-AutoCombo $ui.AutoPriority ([string]$effective.priority)
        Set-AutoCombo $ui.AutoInterval ([string]$effective.interval)
        $selected=@{};foreach($entry in @($effective.order)){if($entry.n){$selected[[int]$entry.n]=$entry}}
        $byId=@{};foreach($r in @($global.rows)){if($r.n){$byId[[int]$r.n]=$r}}
        $ordered=@($effective.order|ForEach-Object{[int]$_.n})+@($global.rows|ForEach-Object{[int]$_.n});$seen=@{}
        $script:autoRows=@(foreach($id in $ordered){
            if($seen.ContainsKey($id) -or !$byId.ContainsKey($id)){continue};$seen[$id]=$true
            $r=$byId[$id];$prior=$selected[$id]
            $same=[bool]($prior -and $prior.key -and $prior.key -eq $r.key)
            $available=[bool]($r.key -and $r.available -ne $false)
            $chosen=$same -or ($available -and $fromGlobal -and $r.selected)
            $low=($null -ne $r.five_hour -and [double]$r.five_hour -le 5) -or ($null -ne $r.week -and [double]$r.week -lt 4) -or ($null -ne $r.left -and [double]$r.left -le 0)
            $ready=[bool]($available -and $r.ready -eq $true -and $r.signal -and !$r.stale -and !$r.blocked -and !$low)
            $status=if($r.status -eq 'disabled'){'Выключен'}elseif($r.status -eq 'mismatch'){'Аккаунт сменился'}elseif($r.status -eq 'duplicate'){'Повтор аккаунта'}elseif(!$available){'Недоступен'}elseif($r.blocked){'Временный сбой · ждём проверки'}elseif($r.stale){'Устаревшие лимиты'}elseif(!$r.signal -or $null -eq $r.left){'Без подтверждённых лимитов'}elseif($low){'Мало лимита · ждём проверки'}elseif($ready){'Готов'}else{'Ждём подтверждения'}
            $owner=[bool]($script:autoTargetId -and $policy.current -eq $id -and $chosen)
            if($owner){$status='Основной · '+$status}
            [pscustomobject]@{
                N=$id;Key=[string]$r.key;Label="#$id";Status=$status;Owner=$owner;Ranks=$r.ranks
                Five=(Get-AutoCounter $r.five_hour);Week=(Get-AutoCounter $r.week)
                FiveReset=(Get-AutoReset $r.resets.five_hour);WeekReset=(Get-AutoReset $r.resets.week)
                Ready=$ready;StatusTone=$(if($ready){$win.Resources['Success']}else{$win.Resources['Muted']})
                Selected=[bool]$chosen;Available=$available;CanChoose=[bool]($available -or $same);Unknown=$(if($same){[bool]$prior.unknown}else{!$r.signal})
            }
        })
        Sort-AutoRows
        $ui.AutoProfiles.ItemsSource=$script:autoRows
        $availableCount=@($script:autoRows|Where-Object Available).Count
        $ui.AutoAll.IsChecked=if($fromGlobal){[bool]$global.all_profiles}else{[bool]($availableCount -gt 0 -and !@($script:autoRows|Where-Object {$_.Available -and !$_.Selected}).Count)}
        $ui.AutoHeading.Text=if(!$script:autoTargetId){'Общий авторежим'}else{'Авторежим этого чата'}
        $ui.AutoPolicyHint.Text=if(!$script:autoTargetId){'Для новых чатов и чатов без своих настроек · Нужен вход в ChatGPT.'}elseif($policy.source -eq 'chat'){'Этот чат использует свои настройки. Верните общие, чтобы наследовать Studio.'}else{'Этот чат наследует Studio. Сохранение создаст отдельные настройки.'}
        if($script:autoTargetId -and $policy.availability -eq 'requires_direct_chatgpt'){$ui.AutoPolicyHint.Text+=' Авто действует только в окнах с прямым входом ChatGPT.'}
        $ui.AutoInherit.Visibility=if($script:autoTargetId -and $policy.source -eq 'chat'){'Visible'}else{'Collapsed'}
    }finally{$script:autoPainting=$false}
    if($ui.AutoNote.Text -like 'Несохранённые изменения*'){$ui.AutoNote.Text='Настройки загружены.'}
    Update-AutoForm
}
function Update-AutoForm{
    if(!$ui.AutoPower -or $script:autoPainting){return}
    $busy=$script:featureJobs -and $script:featureJobs.ContainsKey('auto')
    $confirmed=[bool]($script:autoData -and $script:autoConfirmed -and !$busy -and !$script:autoDirty)
    $ui.AutoForm.IsEnabled=[bool]($script:autoData -and !$busy)
    $ui.AutoPowerLabel.Text=if(!$script:autoData){'—'}elseif($script:autoDirty){if($script:autoEnabled){'Вкл. · *'}else{'Выкл. · *'}}elseif($script:autoEnabled){'Вкл.'}else{'Выкл.'}
    if($confirmed){
        $gradient=[Windows.Media.LinearGradientBrush]::new()
        $gradient.StartPoint=[Windows.Point]::new(0,0);$gradient.EndPoint=[Windows.Point]::new(1,1)
        $gradient.GradientStops.Add([Windows.Media.GradientStop]::new([Windows.Media.ColorConverter]::ConvertFromString('#5548A9'),0))
        $gradient.GradientStops.Add([Windows.Media.GradientStop]::new([Windows.Media.ColorConverter]::ConvertFromString('#276D71'),1))
        $gradient.Freeze();$ui.AutoPower.Background=$gradient
    }else{$ui.AutoPower.Background=$win.Resources['Field']}
    $ui.AutoPower.Foreground=if($confirmed){[Windows.Media.Brushes]::White}else{$win.Resources['ControlText']}
    $ui.AutoLamp.Fill=if($confirmed){$win.Resources['Healthy']}else{$win.Resources['Muted']}
    $readyCount=@($script:autoRows|Where-Object {$_.Selected -and $_.Ready}).Count
    $c=@($script:autoRows|Where-Object Selected).Count;$interval=[string]$ui.AutoInterval.SelectedItem.Tag
    $ui.AutoReadout.Text=if(!$script:autoData){'Нет подтверждённых настроек'}elseif($interval -eq '0'){"$c выбрано · один проход"}elseif($interval){"$c выбрано · проверка каждые $interval мин"}else{'Нет данных'}
    if($script:autoData){$ui.AutoReadout.Text+=" · Готово: $readyCount"}
    $ui.AutoSave.IsEnabled=[bool]($script:autoData -and !$busy -and $script:autoDirty -and (!$script:autoEnabled -or $c -gt 0 -or $interval -in '5','10'))
    $ui.AutoInherit.IsEnabled=[bool]($script:autoData -and !$busy -and $script:autoTargetId)
}
function Mark-AutoDirty{
    if($script:autoPainting){return}
    $script:autoDirty=$true
    if($ui.AutoForm.IsEnabled){$ui.AutoNote.Text='Несохранённые изменения · состояние не подтверждено.'}
    Update-AutoForm
}
function Request-AutoReload{
    if($script:autoDirty -and !(Confirm-Studio 'Отбросить несохранённые изменения авторежима?')){return}
    $script:autoDirty=$false;Start-StudioFeature auto get
}
function Move-AutoProfile([int]$delta){
    $i=$ui.AutoProfiles.SelectedIndex;$j=$i+$delta
    if($i -lt 0 -or $j -lt 0 -or $j -ge $script:autoRows.Count){return}
    if($script:autoRows[$i].Owner -or $script:autoRows[$j].Owner){return}
    $a=$script:autoRows[$i];$script:autoRows[$i]=$script:autoRows[$j];$script:autoRows[$j]=$a
    $ui.AutoProfiles.ItemsSource=$null;$ui.AutoProfiles.ItemsSource=$script:autoRows;$ui.AutoProfiles.SelectedIndex=$j
    $ui.AutoProfiles.ScrollIntoView($a);Set-AutoCombo $ui.AutoPriority 'manual';Mark-AutoDirty
}
$ui.TabProfiles.Add_Click({Select-StudioTab profiles})
$ui.TabAuto.Add_Click({Select-StudioTab auto})
$ui.TabStats.Add_Click({Select-StudioTab stats})
$ui.StatsRefresh.Add_Click({Start-StudioFeature stats refresh})
$ui.AutoReload.Add_Click({Request-AutoReload})
$ui.AutoTargets.Add_SelectionChanged({
    if($script:autoPainting){return}
    if($script:autoDirty -and !(Confirm-Studio 'Отбросить несохранённые изменения?')){
        $script:autoPainting=$true
        try{$ui.AutoTargets.SelectedItem=@($ui.AutoTargets.Items|Where-Object Id -eq $script:autoTargetId)[0]}finally{$script:autoPainting=$false}
        return
    }
    Load-AutoDraft
})
$ui.AutoPower.Add_Click({$script:autoEnabled=!$script:autoEnabled;Mark-AutoDirty})
$ui.AutoInterval.Add_SelectionChanged({Mark-AutoDirty})
$ui.AutoPriority.Add_SelectionChanged({
    if($script:autoPainting -or $ui.AutoPriority.SelectedIndex -lt 0){return}
    if($ui.AutoPriority.SelectedItem.Tag -ne 'manual'){
        $picked=$ui.AutoProfiles.SelectedItem
        Sort-AutoRows
        $ui.AutoProfiles.ItemsSource=$script:autoRows
        if($picked){$ui.AutoProfiles.SelectedItem=$picked}
    }
    Mark-AutoDirty
})
$ui.AutoAll.Add_Click({
    if($script:autoPainting){return}
    foreach($r in $script:autoRows){if($r.Available -or $r.Selected){$r.Selected=[bool]($ui.AutoAll.IsChecked -and ($r.Available -or $r.Selected))}}
    $ui.AutoProfiles.Items.Refresh();Mark-AutoDirty
})
$ui.AutoProfiles.AddHandler([Windows.Controls.Primitives.ButtonBase]::ClickEvent,[Windows.RoutedEventHandler]{
    if($script:autoPainting){return}
    $node=$_.OriginalSource
    if($node -is [Windows.Controls.CheckBox]){
        $node.GetBindingExpression([Windows.Controls.Primitives.ToggleButton]::IsCheckedProperty).UpdateSource()
        if(@($script:autoRows|Where-Object {$_.Available -and !$_.Selected}).Count){$ui.AutoAll.IsChecked=$false}
        Mark-AutoDirty
    }
})
$ui.AutoMoveUp.Add_Click({Move-AutoProfile -1})
$ui.AutoMoveDown.Add_Click({Move-AutoProfile 1})
$ui.AutoSave.Add_Click({
    if(!$script:autoData -or !$script:autoDirty){return}
    $policy=$ui.AutoTargets.SelectedItem.Policy;$selected=@($script:autoRows|Where-Object Selected)
    if($script:autoEnabled -and !$selected.Count -and [string]$ui.AutoInterval.SelectedItem.Tag -eq '0'){return}
    if($script:autoTargetId -and $policy.current){
        $main=@($selected|Where-Object N -eq $policy.current)
        if($main.Count){$selected=$main+@($selected|Where-Object N -ne $policy.current)}
    }
    $body=@{enabled=[bool]$script:autoEnabled;mode=$(if($script:autoEnabled){'auto'}else{'off'});interval=[int]$ui.AutoInterval.SelectedItem.Tag;
        priority=[string]$ui.AutoPriority.SelectedItem.Tag;all_profiles=[bool]$ui.AutoAll.IsChecked;version=$policy.version;
        order=@($selected|ForEach-Object{@{n=[int]$_.N;key=$_.Key;unknown=[bool]$_.Unknown}})}
    if($script:autoTargetId){
        $body.global_version=$script:autoData.Global.version
        Start-StudioFeature auto chat-set $script:autoTargetId $body
    }
    else{Start-StudioFeature auto set '' $body}
})
$ui.AutoInherit.Add_Click({
    if($script:autoTargetId -and (Confirm-Studio 'Удалить индивидуальные настройки этого чата и вернуться к общим?')){
        Start-StudioFeature auto chat-inherit $script:autoTargetId @{version=$ui.AutoTargets.SelectedItem.Policy.version;global_version=$script:autoData.Global.version}
    }
})
Select-StudioTab profiles

function Update-StudioTick {
    $now = [datetime]::UtcNow
    if ($jobPS) { if ($pending.IsCompleted) { Complete-StudioWork }; return }
    if ($script:profilePhase -eq 'failed') { $ui.Sync.Text = 'F5 · повторить'; return }
    if ($linkProcess) {
        $ui.Sync.Text = 'Подключение в терминале…'
        if ($linkProcess.HasExited) {
            $ui.Note.Text = Get-LinkResultNote $linkProcess.ExitCode
            $linkProcess.Dispose(); $script:linkProcess = $null; Invoke-StudioWork manual
        }
        return
    }
    if ($refreshProc) {
        if ($now -gt $script:RefreshDeadline) {
            Stop-Refresh
            $script:LimitsWarning = 'Тайм-аут · показан кэш'
            Show-StudioRows -Rebuild
            $script:NextLimitsAt = $now.AddSeconds(60)
        } elseif ($refreshProc.HasExited -and $script:LimitsOutput.IsCompleted) {
            Receive-BackgroundLimits $slots $refreshProc.ExitCode $script:LimitsOutput
            Stop-Refresh
            if (!$script:LimitsWarning) { $script:stamp = 'Лимиты · ' + (Get-Date -Format HH:mm:ss) }
            Show-StudioRows -Rebuild
        }
    }
    if ($script:pendingReady -and !$refreshProc -and !$jobPS) {
        $script:pendingReady = $false
        Invoke-Quick
        return
    }
    if ($script:AutoLimits -and !$refreshProc -and $now -ge $script:NextLimitsAt) {
        if (Test-LimitsDue $slots $refreshProc $now) { Start-Refresh auto }
        else { $script:NextLimitsAt = $now.AddSeconds(60) }
    }
    $ui.Sync.Text = if ($refreshProc) {'Проверка лимитов…'} elseif ($script:LimitsWarning) {$script:LimitsWarning} else {$stamp}
    if (!$script:AutoLimits -and !$refreshProc) { $ui.Sync.Text += ' · пауза' }
    if ($now -ge $script:RecheckServersAt) { Invoke-StudioWork cache; return }
    if ($now -ge $script:windowTick) {
        $script:windowTick = $now.AddSeconds(1)
        if (Update-ProfileWindows $slots (Get-ProfileWindows) $now) { Show-StudioRows -Rebuild }
    }
    if ($queue.Count -and $now -ge $script:batchAt) {
        $id = $queue.Dequeue()
        $item = $slots | Where-Object Slot -eq $id | Select-Object -First 1
        if ($item.Configured -and (Test-SlotAvailable $item)) { Open-StudioSlot $item }
    }
    if (!$queue.Count) { $ui.Batch.Content = 'Открыть настроенные' }
}

$timer = [Windows.Threading.DispatcherTimer]::new()
$timer.Interval = [TimeSpan]::FromMilliseconds(250)
$script:windowTick = [datetime]::MinValue
$timer.Add_Tick({
    try { Update-StudioFeatures; Update-StudioTick } catch { $ui.Note.Text = 'Ошибка обновления: ' + $_.Exception.Message }
})
$ui.Filter.Add_Click({
    $this.ContextMenu.PlacementTarget = $this
    $this.ContextMenu.Placement = 'Bottom'
    $this.ContextMenu.IsOpen = $true
})
foreach ($option in $ui.Filter.ContextMenu.Items) {
    $option.Add_Click({ $script:filter = $this.Tag; Show-StudioRows })
}
$ui.Settings.Add_Click({ Set-StudioOptions $true })
$ui.Outside.Add_MouseLeftButtonDown({ Set-StudioOptions $false })
$ui.Dismiss.Add_Click({ Set-StudioOptions $false })
$ui.Search.Add_TextChanged({ Show-StudioRows })
$ui.Profiles.AddHandler([Windows.Controls.ScrollViewer]::ScrollChangedEvent, [Windows.Controls.ScrollChangedEventHandler]{
    $right = if ($_.OriginalSource.ComputedVerticalScrollBarVisibility -eq 'Visible') {8+[Windows.SystemParameters]::VerticalScrollBarWidth} else {8}
    if ($ui.Columns.Margin.Right -ne $right) { $ui.Columns.Margin=[Windows.Thickness]::new(14,0,$right,0) }
})
$ui.Profiles.AddHandler([Windows.Controls.Button]::ClickEvent, [Windows.RoutedEventHandler]{
    $btn = $_.OriginalSource
    $row = $btn.DataContext
    if (!$row.Source) {return}
    $ui.Profiles.SelectedItem = $row
    if ($btn.Tag -eq 'open') { Open-StudioSlot $row.Source }
    elseif ($btn.Tag -eq 'enable') {
        if (!(Test-Busy) -and $row.CanToggle) {
            $script:focusId = [int]$row.Source.Slot
            Invoke-StudioWork enable ([pscustomobject]@{Slot=$row.Source.Slot;Enabled=[bool]$row.Source.Disabled;Stamp=$row.Source.ResetStamp})
        }
    }
    elseif ($btn.Tag -eq 'actions') { Open-RowMenu $row $btn }
    $_.Handled = $true
})
$ui.Profiles.Add_ContextMenuOpening({
    $container = [Windows.Controls.ItemsControl]::ContainerFromElement($ui.Profiles,$_.OriginalSource)
    if ($container) { $ui.Profiles.SelectedItem = $container.DataContext }
    elseif ($_.CursorLeft -ne -1) { $_.Handled = $true; return }
    $row = $ui.Profiles.SelectedItem
    if (!$row) { $_.Handled = $true;return }
    $script:actionSlot = [int]$row.Source.Slot
    $rowMenu.ClearValue([Windows.Controls.ContextMenu]::PlacementProperty)
    $rowMenu.ClearValue([Windows.Controls.ContextMenu]::PlacementTargetProperty)
    Update-RowMenu $row.Source
})
foreach ($option in $rowMenu.Items) {
    if ($option -is [Windows.Controls.MenuItem]) {
        $option.Add_Click({
            $target = Get-RowActionTarget
            if (!$target) {return}
            switch ($this.Tag) {
                'launch' { Open-StudioSlot $target }
                'link' { if (Test-CanLinkLimits $target) { Start-StudioConsole $target.Slot } }
                'reset' { Request-ProfileReset $target }
                'stop' { if ($target.Running) { Request-Stop $target.Slot } }
            }
        })
    }
}
$ui.Profiles.Add_MouseDoubleClick({
    $container = [Windows.Controls.ItemsControl]::ContainerFromElement($ui.Profiles,$_.OriginalSource)
    if (!$container -or $_.ChangedButton -ne 'Left') {return}
    $node = $_.OriginalSource
    while ($node -and $node -ne $container) {
        if ($node -is [Windows.Controls.Primitives.ButtonBase]) {return}
        $node = [Windows.Media.VisualTreeHelper]::GetParent($node)
    }
    Open-StudioSlot $container.DataContext.Source
})
$ui.Quick.Add_Click({ Invoke-Quick })
$ui.NewSlot.Add_Click({ Invoke-Quick -EmptySlot })
$ui.StopAll.Add_Click({ Set-StudioOptions $false; Request-Stop 'all' })
$ui.Terminal.Add_Click({ Set-StudioOptions $false; Start-StudioConsole })
$ui.Batch.Add_Click({
    Set-StudioOptions $false
    if ($queue.Count) { $queue.Clear(); $ui.Batch.Content = 'Открыть настроенные'; return }
    if (Test-Busy) { return }
    $todo = @($slots | Where-Object { $_.Configured -and (Test-SlotAvailable $_) })
    if (!$todo.Count) { $ui.Note.Text = 'Нет настроенных слотов для открытия.'; return }
    if (Confirm-Studio "Открыть настроенные слоты ($($todo.Count)) по очереди?") {
        foreach ($s in $todo) { $queue.Enqueue($s.Slot) }
        $script:batchAt = [datetime]::UtcNow
        $ui.Batch.Content = 'Отменить очередь'
    }
})
$ui.Refresh.Add_Click({ Request-Refresh })
$ui.Auto.Add_Click({
    $script:AutoLimits = !$script:AutoLimits
    if ($script:AutoLimits) { $script:NextLimitsAt = [datetime]::UtcNow; $ui.Auto.Content = 'Приостановить автообновление' }
    else { $ui.Auto.Content = 'Включить автообновление · 60 с' }
})
$ui.Apply.Add_Click({
    if (Test-Busy) { return }
    if ($ui.Amount.Text -notmatch '^\d{1,3}$' -or [int]$ui.Amount.Text -notin (1..500)) {
        [void]$ui.Amount.Focus(); $ui.Amount.SelectAll(); $ui.Note.Text = 'Введите число от 1 до 500.'; return
    }
    $want = [int]$ui.Amount.Text
    [void](Update-ProfileWindows $slots (Get-ProfileWindows))
    foreach ($s in $slots) {
        if ($s.SignedIn -or $s.Running -or $s.WindowState -in 'open','starting') { $want = [Math]::Max($want,[int]$s.Slot) }
    }
    Stop-Refresh
    $script:SlotCount = $script:Cfg.slot_count = $want
    $ui.Amount.Text = [string]$want
    Save-Config -Path $script:CfgFile -Cfg $script:Cfg
    Set-StudioOptions $false
    $ui.Note.Text = "Слотов: $want (с учётом активных)."
    Invoke-StudioWork resize
})
$ui.Mode.Content = $modes[$script:Cfg.default_mode] + '  ▾'
$ui.Mode.Add_Click({
    $this.ContextMenu.PlacementTarget = $this
    $this.ContextMenu.Placement = 'Bottom'
    $this.ContextMenu.IsOpen = $true
})
foreach ($option in $ui.Mode.ContextMenu.Items) {
    $option.Add_Click({
        $script:Cfg.default_mode = $this.Name.ToLowerInvariant()
        $ui.Mode.Content = $modes[$script:Cfg.default_mode] + '  ▾'
        Save-Config -Path $script:CfgFile -Cfg $script:Cfg
    })
}
$win.Add_PreviewKeyDown({
    if ($ui.Options.Visibility -eq 'Visible') {
        if ($_.Key -eq 'Escape') { Set-StudioOptions $false; $_.Handled = $true }
        elseif ($_.Key -eq 'Return' -and $ui.Amount.IsKeyboardFocused) {
            if (!$_.IsRepeat) { $ui.Apply.RaiseEvent([Windows.RoutedEventArgs]::new([Windows.Controls.Button]::ClickEvent)) }
            $_.Handled = $true
        }
        return
    }
    if ($script:studioTab -ne 'profiles') {
        if ($_.Key -eq 'F5') {
            if (!$_.IsRepeat) { if ($script:studioTab -eq 'stats') { Start-StudioFeature stats refresh } else { Request-AutoReload } }
            $_.Handled = $true
        }
        return
    }
    if ($_.Key -eq 'F' -and [Windows.Input.Keyboard]::Modifiers -eq 'Control') { [void]$ui.Search.Focus(); $ui.Search.SelectAll() }
    elseif ($_.Key -eq 'Escape') { if ($script:pendingReady) { $ui.Note.Text='Быстрый запуск отменён.'; $script:pendingReady=$false }; $ui.Search.Clear(); [void]$ui.Profiles.Focus() }
    elseif ($_.Key -eq 'F5') { if (!$_.IsRepeat) { Request-Refresh } }
    elseif ($_.Key -eq 'Return') {
        if ([Windows.Input.Keyboard]::FocusedElement -is [Windows.Controls.Button] -and !$ui.Quick.IsKeyboardFocused) {return}
        if (!$_.IsRepeat) { Invoke-Quick }
    } else { return }
    $_.Handled = $true
})
$win.Add_Closing({
    if (($jobPS -and $operationName -in 'reset','enable') -or ($script:featureJobs.ContainsKey('auto') -and $script:featureJobs.auto.Operation -ne 'get')) {
        $_.Cancel = $true
        $ui.Note.Text = 'Дождитесь завершения изменения профиля перед закрытием Studio.'
    }
})
$win.Add_ContentRendered({ if (!$timer.IsEnabled) { Invoke-StudioWork opening; $timer.Start() } })
Show-StudioRows -Rebuild
try { [void]$win.ShowDialog() }
finally {
    $timer.Stop()
    foreach ($task in @($script:featureJobs.Values)) { $task.PS.Stop(); $task.PS.Dispose() }
    Stop-Refresh
    if ($jobPS) { $jobPS.Stop(); $jobPS.Dispose(); $script:jobPS = $null }
    Update-RefreshIndicator
    if ($linkProcess) { $linkProcess.Dispose() }
}
