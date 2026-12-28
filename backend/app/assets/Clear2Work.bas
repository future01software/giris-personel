Attribute VB_Name = "Clear2Work"
Option Explicit

' Clear2Work acil durum yedegi makrolari.
' Turkce harfler kaynak kod sayfasina bagli kalmasin diye TR() ile ChrW'den uretilir.
' Hucre adresleri yerine dosyadaki tanimli adlar kullanilir:
'   PanelKisi, PanelMesaj, PersonelAd, PersonelYetki, PersonelNeden, PersonelIceride, DefterBaslik

Private Function TR(ByVal s As String) As String
    s = Replace(s, "{i}", ChrW(305))
    s = Replace(s, "{I}", ChrW(304))
    s = Replace(s, "{s}", ChrW(351))
    s = Replace(s, "{S}", ChrW(350))
    s = Replace(s, "{g}", ChrW(287))
    s = Replace(s, "{G}", ChrW(286))
    s = Replace(s, "{u}", ChrW(252))
    s = Replace(s, "{U}", ChrW(220))
    s = Replace(s, "{o}", ChrW(246))
    s = Replace(s, "{O}", ChrW(214))
    s = Replace(s, "{c}", ChrW(231))
    s = Replace(s, "{C}", ChrW(199))
    TR = s
End Function

Private Function Sade(ByVal s As String) As String
    s = Replace(s, ChrW(304), "i")
    s = Replace(s, ChrW(305), "i")
    s = Replace(s, ChrW(350), "s")
    s = Replace(s, ChrW(351), "s")
    s = Replace(s, ChrW(286), "g")
    s = Replace(s, ChrW(287), "g")
    s = Replace(s, ChrW(220), "u")
    s = Replace(s, ChrW(252), "u")
    s = Replace(s, ChrW(214), "o")
    s = Replace(s, ChrW(246), "o")
    s = Replace(s, ChrW(199), "c")
    s = Replace(s, ChrW(231), "c")
    Sade = LCase(Trim(s))
End Function

Private Function R(ByVal ad As String) As Range
    Set R = ThisWorkbook.Names(ad).RefersToRange
End Function

Private Sub Mesaj(ByVal metin As String)
    R("PanelMesaj").Value = Format(Now, "hh:nn") & "   " & metin
End Sub

Private Function KisiSirasi(ByVal ad As String) As Long
    Dim c As Range, i As Long, hedef As String
    hedef = Sade(ad)
    i = 0
    For Each c In R("PersonelAd").Cells
        i = i + 1
        If Sade(CStr(c.Value)) = hedef And hedef <> "" Then
            KisiSirasi = i
            Exit Function
        End If
    Next c
    KisiSirasi = 0
End Function

Public Sub GirisYaz()
    HareketYaz True
End Sub

Public Sub CikisYaz()
    HareketYaz False
End Sub

Private Sub HareketYaz(ByVal giris As Boolean)
    Dim ad As String, i As Long, yetki As String, neden As String, iceride As String
    Dim hareket As String, notu As String

    ad = Trim(CStr(R("PanelKisi").Value))
    If ad = "" Then
        MsgBox TR("{O}nce Panel'deki KI{S}I kutusundan bir ki{s}i se{c}in ya da KI{S}I ARA d{u}{g}mesine bas{i}n."), vbExclamation, "Clear2Work"
        Exit Sub
    End If
    i = KisiSirasi(ad)
    If i = 0 Then
        MsgBox ad & TR(" personel listesinde bulunamad{i}."), vbExclamation, "Clear2Work"
        Exit Sub
    End If

    Application.Calculate
    ad = CStr(R("PersonelAd").Cells(i, 1).Value)
    yetki = CStr(R("PersonelYetki").Cells(i, 1).Value)
    neden = CStr(R("PersonelNeden").Cells(i, 1).Value)
    iceride = CStr(R("PersonelIceride").Cells(i, 1).Value)

    If giris Then
        hareket = TR("G{I}R{I}{S}")
        If yetki <> "Uygun" Then
            If MsgBox(ad & TR(" G{I}R{I}{S} YAPAMAZ.") & vbLf & vbLf & TR("Neden: ") & neden & vbLf & vbLf & _
                      TR("Yine de kay{i}t yaz{i}ls{i}n m{i}? (Kay{i}da 'yetkisiz giri{s}' notu d{u}{s}{u}l{u}r)"), _
                      vbYesNo + vbCritical + vbDefaultButton2, "Clear2Work") <> vbYes Then
                Mesaj ad & TR(" i{c}in giri{s} YAZILMADI (yetkisi yok).")
                Exit Sub
            End If
            notu = TR("Yetkisiz giri{s} - onayla yaz{i}ld{i}")
        End If
        If iceride = "Evet" Then
            If MsgBox(ad & TR(" zaten i{c}eride g{o}r{u}n{u}yor. Yine de G{I}R{I}{S} yaz{i}ls{i}n m{i}?"), _
                      vbYesNo + vbQuestion, "Clear2Work") <> vbYes Then Exit Sub
        End If
    Else
        hareket = TR("{C}IKI{S}")
        If iceride <> "Evet" Then
            If MsgBox(ad & TR(" i{c}eride g{o}r{u}nm{u}yor. Yine de {C}IKI{S} yaz{i}ls{i}n m{i}?"), _
                      vbYesNo + vbQuestion, "Clear2Work") <> vbYes Then Exit Sub
        End If
    End If

    Dim ws As Worksheet, hdr As Range, satir As Long, sut As Long
    Set hdr = R("DefterBaslik")
    Set ws = hdr.Worksheet
    sut = hdr.Column
    satir = ws.Cells(ws.Rows.Count, sut + 2).End(xlUp).Row + 1
    If satir <= hdr.Row Then satir = hdr.Row + 1

    ws.Cells(satir, sut).Value = Date
    ws.Cells(satir, sut + 1).Value = Time
    ws.Cells(satir, sut + 2).Value = ad
    ws.Cells(satir, sut + 3).Value = hareket
    If notu <> "" Then ws.Cells(satir, sut + 6).Value = notu
    If Not ws.Cells(satir, sut + 4).HasFormula And satir > hdr.Row + 1 Then
        ws.Range(ws.Cells(satir - 1, sut + 4), ws.Cells(satir - 1, sut + 5)).Copy ws.Cells(satir, sut + 4)
    End If

    Application.Calculate
    Mesaj ad & " " & hareket & TR(" yaz{i}ld{i}  (Kap{i} Defteri, sat{i}r ") & satir & ")"
End Sub

Public Sub Yenile()
    Application.CalculateFull
    Mesaj TR("Panel yenilendi: ") & Format(Now, "dd.mm.yyyy hh:nn")
End Sub

Public Sub KisiAra()
    Dim q As String, c As Range, bulunan As Collection, liste As String
    Dim n As Long, secim As String, adet As Long

    q = Trim(InputBox(TR("Aranacak isim (bir k{i}sm{i} yeterli):"), TR("Ki{s}i Ara")))
    If q = "" Then Exit Sub

    Set bulunan = New Collection
    For Each c In R("PersonelAd").Cells
        If CStr(c.Value) <> "" Then
            If InStr(1, Sade(CStr(c.Value)), Sade(q), vbBinaryCompare) > 0 Then bulunan.Add CStr(c.Value)
        End If
    Next c

    If bulunan.Count = 0 Then
        MsgBox TR("'") & q & TR("' ile e{s}le{s}en ki{s}i yok."), vbInformation, TR("Ki{s}i Ara")
        Exit Sub
    End If

    If bulunan.Count = 1 Then
        secim = bulunan(1)
    Else
        adet = bulunan.Count
        If adet > 20 Then adet = 20
        For n = 1 To adet
            liste = liste & n & ") " & bulunan(n) & vbLf
        Next n
        If bulunan.Count > 20 Then liste = liste & TR("... ve ") & (bulunan.Count - 20) & TR(" ki{s}i daha (aramay{i} daralt{i}n)") & vbLf
        q = Trim(InputBox(liste & vbLf & TR("Numaray{i} yaz{i}n:"), TR("Ki{s}i Ara - ") & bulunan.Count & TR(" sonu{c}")))
        If q = "" Then Exit Sub
        If Not IsNumeric(q) Then Exit Sub
        n = CLng(q)
        If n < 1 Or n > adet Then Exit Sub
        secim = bulunan(n)
    End If

    R("PanelKisi").Value = secim
    R("PanelKisi").Worksheet.Activate
    R("PanelKisi").Select
    Application.Calculate
    Mesaj secim & TR(" se{c}ildi. G{I}R{I}{S} / {C}IKI{S} d{u}{g}meleriyle kay{i}t yazabilirsiniz.")
End Sub
