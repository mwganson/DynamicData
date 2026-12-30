# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileNotice: Part of the Dynamic Data addon.

################################################################################
#                                                                              #
#   Copyright (c) 2018 Mark Ganson ( TheMarkster )                             #
#                                                                              #
#   This library is free software; you can redistribute it and/or modify it    #
#   under the terms of the GNU Lesser General Public License as published      #
#   by the Free Software Foundation; either version 2.1 of the License, or     #
#   (at your option) any later version.                                        #
#                                                                              #
#   This library is distributed in the hope that it will be useful,            #
#   but WITHOUT ANY WARRANTY; without even the implied warranty of             #
#   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.                       #
#                                                                              #
#   See the GNU Lesser General Public License for more details.                #
#                                                                              #
#   You should have received a copy of the GNU Lesser General Public License   #
#   along with this library; if not, write to the Free Software Foundation,    #
#   Inc., 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA           #
#                                                                              #
################################################################################

__title__   = "DynamicData"
__author__  = "Mark Ganson <TheMarkster>"
__url__     = "https://github.com/mwganson/DynamicData"
__date__    = "2026.12.29"
__version__ = "2.83"

version = float(__version__)
mostRecentTypes=[]
mostRecentTypesLength = 5 #will be updated from parameters


from FreeCAD import Gui
from PySide import QtCore, QtGui
try:
    from PySide import QtWidgets
except:
    QtWidgets = QtGui #compatibility for older versions of FreeCAD

import FreeCAD, FreeCADGui, os, sys, math, re, ast, json
App = FreeCAD
Gui = FreeCADGui
__dir__ = os.path.dirname(__file__)
iconPath = os.path.join( __dir__, 'Resources', 'icons' )
uiPath = os.path.join( __dir__, 'Resources', 'ui' )

keepToolbar = True
windowFlags = QtCore.Qt.WindowTitleHint | QtCore.Qt.WindowCloseButtonHint

class DynamicDataBaseCommandClass:
    """Base class for all commands to provide some common code"""
    #select objects dialog class
    class SelectObjects(QtGui.QDialog):
        def __init__(self, objects, label=""):
            QtGui.QDialog.__init__(self)
            scrollContents = QtGui.QWidget()
            scrollingLayout = QtGui.QVBoxLayout(self)
            scrollContents.setLayout(scrollingLayout)
            scrollArea = QtGui.QScrollArea()
            scrollArea.setVerticalScrollBarPolicy(QtGui.Qt.ScrollBarAlwaysOn)
            scrollArea.setHorizontalScrollBarPolicy(QtGui.Qt.ScrollBarAlwaysOff)
            scrollArea.setWidgetResizable(True)
            scrollArea.setWidget(scrollContents)
            self.signalsBlocked = False

            vBoxLayout = QtGui.QVBoxLayout(self)
            vBoxLayout.addWidget(QtGui.QLabel(label))
            self.all = QtGui.QCheckBox("All")
            self.all.stateChanged.connect(self.allStateChanged)
            vBoxLayout.addWidget(self.all)
            vBoxLayout.addWidget(scrollArea)
            self.setLayout(vBoxLayout)
            buttons = QtGui.QDialogButtonBox(
                QtGui.QDialogButtonBox.Ok.__or__(QtGui.QDialogButtonBox.Cancel),
                QtCore.Qt.Horizontal, self)
            buttons.accepted.connect(self.accept)
            buttons.rejected.connect(self.reject)
            self.checkBoxes = []
            self.selected = []
            for ii,object in enumerate(objects):
                self.checkBoxes.append(QtGui.QCheckBox(object))
                self.checkBoxes[-1].setCheckState(self.all.checkState())
                self.checkBoxes[-1].stateChanged.connect(self.checkStateChanged)
                scrollingLayout.addWidget(self.checkBoxes[-1])
            vBoxLayout.addWidget(buttons)

        def checkStateChanged(self, arg):
            if not arg:
                self.signalsBlocked = True
                self.all.setCheckState(QtCore.Qt.Unchecked)
                self.signalsBlocked = False

        def allStateChanged(self, arg):
            if self.signalsBlocked:
                return
            self.checkAll(self.all.checkState())

        def checkAll(self, state):
            for cb in self.checkBoxes:
                cb.setCheckState(state)

        def accept(self):
            self.selected = []
            for cb in self.checkBoxes:
                if cb.isChecked():
                    self.selected.append(cb.text())
            super().accept()

        ### end of SelectObjects class definition
    def processLinkTypes(self, ptype, doc, value):
        """processes value as a string in the form of [obj, obj2] where obj and obj2
           are the names or labels of objects in document doc and returns a list of
           the actual document objects.  Supports Link, LinkList, and LinkSubList and
           related types, including XLink, etc.

           If ptype is a full property type, such as "App::PropertyLinkGlobal", then
           the caller needs to use ptype.replace("App::Property","") when calling.
        """
        if ptype in ["Link",
                    "LinkChild",
                    "LinkGlobal",
                    "PlacementLink",
                    "XLink",
                    "XLinkSub",]:
            if value:
                link = self.getLink(value, doc, "X" in ptype)
                return link
        elif ptype in ["LinkList","LinkListChild","LinkListGlobal","XLinkList"]:
            if value:
                links = self.getLinkList(value, doc, "X" in ptype)
                return links
        elif ptype in ["LinkSubList",
                      "LinkSubListChild",
                      "LinkSubListGlobal",
                      "LinkSubListHidden",
                      "XLinkSubList",
                    ] and value:
            links = self.getLinkSubList(value, doc, "X" in value)
            return links

    def getLinkSubList(self, userstring, doc, allow_crossdocument=False):
        """Converts LinkSubList or XLinkSubList input into a list of
        (DocumentObject, subelement_tuple) pairs.

        Accepts unquoted strings such as:
        [(Sphere,(Vertex1,Face1)),(container_test#Cube,(Face1))]
        """
        if not userstring:
            return []
        if isinstance(userstring, str):
            try:
                cleaned = re.sub(
                    r'(?<![\w"#])([\w#]+)(?![\w"])',
                    r'"\1"',
                    userstring
                )
                names = ast.literal_eval(cleaned)
            except Exception as exc:
                FreeCAD.Console.PrintCritical(
                    f"LinkSubList parsing error: {type(exc).__name__}: {exc}\n"
                )
                raise EvalError(f"cannot evaluate {userstring}")
        else:
            names = userstring
        links = []
        for name, subelements in names:
            if isinstance(name, str) and "#" in name:
                docname, objname = name.split("#", 1)
                target_doc = FreeCAD.getDocument(docname)
                if target_doc is None:
                    raise EvalError(f"Document not found: {docname}")
                if target_doc != doc and not allow_crossdocument:
                    raise EvalError(
                        "Property does not support cross-document linking; "
                        "see the XLinkSubList family of property types."
                    )
            else:
                target_doc = doc
                objname = name
            link = self.getObjectByNameOrLabel(objname, target_doc)
            if link is None:
                raise EvalError(f"getLinkSubList() -> Object not found: {name}")
            if isinstance(subelements, str):
                subelements = (subelements,)
            links.append((link, subelements))
        return links

    def getLinkList(self, userstring, doc, allow_crossdocument=False):

        """Converts LinkList or XLinkList input into a list of DocumentObjects.

        Accepts unquoted strings such as:
        [Sphere,Cube]
        [Sphere,container_test2#Cube]
        """

        if not userstring:
            return []
        if isinstance(userstring, str):
            try:
                cleaned = re.sub(
                    r'(?<![\w"#])([\w#]+)(?![\w"])',
                    r'"\1"',
                    userstring
                )
                names = ast.literal_eval(cleaned)
            except Exception:
                raise EvalError(f"cannot evaluate {userstring}")
        else:
            names = userstring
        links = []
        for name in names:
            if isinstance(name, str) and "#" in name:
                docname, objname = name.split("#", 1)
                target_doc = FreeCAD.getDocument(docname)
                if target_doc is None:
                    raise EvalError(f"Document not found: {docname}")
                if target_doc != doc and not allow_crossdocument:
                    raise EvalError(
                        "Property does not support cross-document linking; "
                        "see XLinkList."
                    )
            else:
                target_doc = doc
                objname = name
            link = self.getObjectByNameOrLabel(objname, target_doc)
            if link is None:
                raise EvalError(f"getLinkList() -> Object not found: {name}")
            links.append(link)
        return links

    def getLink(self, userstring, doc, allow_crossdocument = False):
        """userstring will be of the form ObjectNameOrLabel"""
        if allow_crossdocument and "#" in userstring:
            docname, objname = userstring.split("#", 1)
            target_doc = FreeCAD.getDocument(docname)
            link = self.getObjectByNameOrLabel(objname, target_doc)
            return link
        elif not allow_crossdocument and "#" in userstring:
            raise EvalError("Cross document linking not allowed for this property type.")
        link = self.getObjectByNameOrLabel(userstring, doc)
        if link is None:
            raise EvalError(f"getLink() -> Object not found: {userstring}")
        return link

    def getObjectByNameOrLabel(self, nameOrLabel, doc):
        """returns None if object is not found"""
        retval = doc.getObject(nameOrLabel)
        if retval:
            return retval
        retval = doc.getObjectsByLabel(nameOrLabel)
        if retval:
            return retval[0]
        return None
    def getSelectedObjects(self, objs, label="", checkAll=True):
        """opens a dialog with objs (strings) in a checkboxed list, returns list of selected"""
        if objs:
            dlg = DynamicDataBaseCommandClass.SelectObjects(objs,label)
            if checkAll:
                dlg.all.setCheckState(QtCore.Qt.Checked)
            else:
                dlg.all.setCheckState(QtCore.Qt.Unchecked)
            ok = dlg.exec_()
            if not ok:
                return []
            return dlg.selected
        return []

    @property
    def PropertyTypes(self):
         return [
            "Acceleration",
            "AmountOfSubstance",
            "Angle",
            "Area",
            "AreaMomentOfInertia",
            "Bool",
            "Color",
            "CompressiveStrength",
            "CurrentDensity",
            "Density",
            "Direction",
            "DissipationRate",
            "Distance",
            "DynamicViscosity",
            "ElectricCharge",
            "ElectricCurrent",
            "ElectricPotential",
            "ElectricalCapacitance",
            "ElectricalConductance",
            "ElectricalConductivity",
            "ElectricalInductance",
            "ElectricalResistance",
            "ElectromagneticPotential",
            "Enumeration",
            "File",
            "FileIncluded",
            "Float",
            "FloatConstraint",
            "FloatList",
            "Font",
            "Force",
            "Frequency",
            "HeatFlux",
            "Integer",
            "IntegerConstraint",
            "IntegerList",
            "InverseArea",
            "InverseLength",
            "InverseVolume",
            "KinematicViscosity",
            "Length",
            "Link",
            "LinkChild",
            "LinkGlobal",
            "LinkHidden",
            "LinkList",
            "LinkListChild",
            "LinkListGlobal",
            "LinkListHidden",
            "LinkSub",
            "LinkSubChild",
            "LinkSubGlobal",
            "LinkSubHidden",
            "LinkSubList",
            "LinkSubListChild",
            "LinkSubListGlobal",
            "LinkSubListHidden",
            "LuminousIntensity",
            "MagneticFieldStrength",
            "MagneticFlux",
            "MagneticFluxDensity",
            "Magnetization",
            "Map",
            "Mass",
            "MassMomentOfInertia",
            "Material",
            "MaterialList",
            "Matrix",
            "Moment",
            "Path",
            "Percent",
            "PersistentObject",
            "Placement",
            "PlacementLink",
            "PlacementList",
            "Position",
            "Power",
            "Precision",
            "Pressure",
            "Quantity",
            "QuantityConstraint",
            "Rotation",
            "ShearModulus",
            "SpecificEnergy",
            "SpecificHeat",
            "Speed",
            "Stiffness",
            "StiffnessDensity",
            "String",
            "StringList",
            "SurfaceChargeDensity",
            "Temperature",
            "ThermalConductivity",
            "ThermalExpansionCoefficient",
            "ThermalTransferCoefficient",
            "Time",
            "UltimateTensileStrength",
            "VacuumPermittivity",
            "Vector",
            "VectorList",
            "VectorDistance",
            "Velocity",
            "Volume",
            "VolumeChargeDensity",
            "VolumeFlowRate",
            "VolumetricThermalExpansionCoefficient",
            "Work",
            "XLink",
            "XLinkList",
            "XLinkSub",
            "XLinkSubChild",
            "XLinkSubGlobal",
            "XLinkSubHidden",
            "XLinkSubList",
            "YieldStrength",
            "YoungsModulus",]


    def getAllProperties(self, obj, includeViewProps=False, blacklist=[]):
        """get all the properties that we might want to copy or set"""
        props = [prop for prop in obj.PropertiesList if not prop in blacklist]
        if includeViewProps:
            viewProps = [f"(view) {prop}" for prop in obj.ViewObject.PropertiesList if not prop in blacklist]
        else:
            viewProps = []
        return props + viewProps

    def getOutExpr(self, obj, prop):
        """get the expression set for this property, if any"""
        #expr will be a list of tuples[(propname, expression)]
        expressions = obj.ExpressionEngine
        expr = ""
        for expression in expressions:
            if prop == expression[0]:
                expr = expression[1]
        return expr

    def getDynamicProperties(self, obj):
        """get the list of the dynamic properties of obj"""
        props = [p for p in obj.PropertiesList if self.isDynamic(obj, p)]
        return props

    def isContainerClassInstalled(self, obj):
        """Check if the Container proxy is already installed"""
        return obj.Proxy is not None

    def toggleContainerClass(self, obj, on=True):
        """Toggles the dd object proxy to the Container class or None."""
        if on:
            Container(obj)
            ContainerVP(obj.ViewObject)
            obj.Proxy.containerInstalled(obj)
        else:
            obj.Proxy = None
            obj.ViewObject.Proxy = 0

    def getGroup(self, obj, prop):
        """return the name of the group this property is in"""
        if not obj:
            return None
        if not prop in obj.PropertiesList:
            return None
        return obj.getGroupOfProperty(prop)

    def getGroups(self, obj, skipList=[]):
        """get the groups of obj, skipping those in skipList"""
        props = [p for p in obj.PropertiesList if obj.getPropertyStatus(p) == [21]]
        groups = []
        for prop in props:
            group = obj.getGroupOfProperty(prop)
            if group and not group in groups and not group in skipList:
                groups.append(group)
        return groups

    def isDynamic(self, obj, prop):
        """checks whether prop is a dynamic property and not a built-in property
        of obj"""
        if prop == "DynamicData":
            return False
        isSo = False
        try:
            oldGroup = obj.getGroupOfProperty(prop)
            obj.setGroupOfProperty(prop,"test")
            obj.setGroupOfProperty(prop,oldGroup)
            isSo = True
        except:
            isSo = False
        return isSo

    def isDDObject(self, obj):
        """checks if this is a DynamicData object"""
        return hasattr(obj, "DynamicData")

    def isUnit(self, name):
        """check if name is a reserved keyword for units, such as T or k"""
        #if parsing quantity succeeds, it means this name is a reserved keyword
        try:
            FreeCAD.Units.parseQuantity(name)
            return True
        except:
            return False

    def isValidName(self, obj, name):
        isUnit = self.isUnit(name)
        return name == self.fixName(obj, name) and not self.isUnit(name)

    def getNewPropertyNameCandidate(self, obj, candidate):
        """arguments: (obj, candidate) Takes candidate as a starting point and finds a new unique name based on it
        Example: candidate = "Length23" and there already exists in obj a "Length23",
        so this function would try Length24, Length25, etc. until a new unique name is found"""

        if not hasattr(obj, candidate) and not self.isUnit(candidate):
            return candidate

        # Use regular expression to extract base name and number
        match = re.match(r'^(.*?)(\d*)$', candidate)
        base_name, number_suffix = match.groups() if match else (candidate, '')
        idx = int(number_suffix) if number_suffix else 1

        if self.isUnit(base_name):
            base_name = f"{base_name}_"

        while hasattr(obj, f"{base_name}{idx}"):
            idx += 1

        new_candidate = f"{base_name}{idx}"
        return new_candidate

    def fixName(self, obj, name):
        """fixes a name so it can be a valid property name"""
        pattern = re.compile(r'^\d') #can't begin with a number
        pattern2 = re.compile(r'[^0-9a-zA-Z]') #no non-alphanumerics
        REPLACEMENTS = {
            " ": "_",
            ".": "_",
            "ä": "ae",
            "ö": "oe",
            "ü": "ue",
            "Ä": "Ae",
            "Ö": "Oe",
            "Ü": "Ue",
            "ß": "ss",
            "'": ""
        }
        new_name = name
        for k,v in REPLACEMENTS.items():
            new_name = new_name.replace(k, v)
        if pattern.match(new_name):
            new_name = f"_{new_name}"
        new_name = re.sub(pattern2, '_', new_name) #replace with _'s

        if self.isUnit(new_name):
            new_name = self.getNewPropertyNameCandidate(obj, new_name)
        return new_name


#######################################################################################
# Keep Toolbar active even after leaving workbench

class DynamicDataSettingsCommandClass(DynamicDataBaseCommandClass):
    """Settings, currently only whether to keep toolbar after leaving workbench"""
    global mostRecentTypes

    class DynamicDataSettingsDlg(QtGui.QDialog):

        pg = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/DynamicData")

        def __init__(self):
            super(DynamicDataSettingsCommandClass.DynamicDataSettingsDlg, self).__init__(Gui.getMainWindow())
            self.setAttribute(QtCore.Qt.WA_DeleteOnClose, True)
            self.setAttribute(QtCore.Qt.WA_WindowPropagation, True)
            self.form = Gui.PySideUic.loadUi(uiPath + "/dynamicdataprefs.ui")
            self.setWindowTitle(self.form.windowTitle()+" v."+__version__)
            self.setWindowIcon(QtGui.QIcon("Resources/icons/Settings.svg"))
            lay = QtGui.QVBoxLayout(self)
            lay.addWidget(self.form)
            self.setLayout(lay)
            self.form.KeepToolbar.setChecked(self.pg.GetBool('KeepToolbar', True))
            self.form.HideQuantityData.setChecked(self.pg.GetBool('HideQuantityData', False))
            self.form.ContainerClass.setChecked(self.pg.GetBool('ContainerClass', True))
            self.form.SupportUnnamedConstraints.setChecked(self.pg.GetBool("SupportUnnamedConstraints", True))
            self.form.CondensedToolbar.setChecked(self.pg.GetBool('CondensedToolbar', True))
            self.form.SupportViewObjectProperties.setChecked(self.pg.GetBool('SupportViewObjectProperties', False))
            self.form.AddToActiveContainer.setChecked(self.pg.GetBool('AddToActiveContainer', False))
            self.form.CheckForUpdates.setChecked(self.pg.GetBool('CheckForUpdates', True))
            self.form.AddToFreeCADPreferences.setChecked(self.pg.GetBool("AddToFreeCADPreferences",True))
            self.form.mruLength.setValue(self.pg.GetInt('mruLength', 5))

        def closeEvent(self, event):
            self.pg.SetBool('KeepToolbar', self.form.KeepToolbar.isChecked())
            self.pg.SetBool('HideQuantityData', self.form.HideQuantityData.isChecked())
            self.pg.SetBool('ContainerClass', self.form.ContainerClass.isChecked())
            self.pg.SetBool('SupportUnnamedConstraints', self.form.SupportUnnamedConstraints.isChecked())
            self.pg.SetBool('CondensedToolbar', self.form.CondensedToolbar.isChecked())
            self.pg.SetBool('SupportViewObjectProperties', self.form.SupportViewObjectProperties.isChecked())
            self.pg.SetBool('AddToActiveContainer', self.form.AddToActiveContainer.isChecked())
            self.pg.SetBool('CheckForUpdates', self.form.CheckForUpdates.isChecked())
            self.pg.SetBool('AddToFreeCADPreferences',self.form.AddToFreeCADPreferences.isChecked())
            self.pg.SetInt('mruLength', self.form.mruLength.value())
            super(DynamicDataSettingsCommandClass.DynamicDataSettingsDlg, self).closeEvent(event)

    def __init__(self):
        pass

    def GetResources(self):
        return {'Pixmap'  : os.path.join( iconPath , 'Settings.svg'), # the name of an icon file available in the resources
                'MenuText': "&Settings",
                'Accel'   : "Ctrl+Shift+D,S",
                'ToolTip' : "Workbench settings dialog"}

    def Activated(self):
        dlg = self.DynamicDataSettingsDlg()
        dlg.open()

    def IsActive(self):
        return True


#Gui.addCommand("DynamicDataKeepToolbar", DynamicDataKeepToolbarCommandClass())
####################################################################################
# Create the dynamic data container object

class DynamicDataCreateObjectCommandClass(DynamicDataBaseCommandClass):
    """Create Object command"""

    def GetResources(self):
        return {'Pixmap'  : os.path.join( iconPath , 'CreateObject.svg'),
                'MenuText': "&Create Object",
                'Accel'   : "Ctrl+Shift+D,C",
                'ToolTip' : "Create the DynamicData object to contain the custom properties"}

    def Activated(self):
        doc = FreeCAD.ActiveDocument
        doc.openTransaction("CreateObject")
        a = doc.addObject("App::FeaturePython","dd")
        pg = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/DynamicData")
        if pg.GetBool('ContainerClass', True):
            self.toggleContainerClass(a, True)

        a.addProperty("App::PropertyStringList","DynamicData").DynamicData=self.getHelp()
        setattr(a.ViewObject,'DisplayMode',['0']) #avoid enumeration -1 warning
        doc.commitTransaction()
        Gui.Selection.clearSelection()
        pg = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/DynamicData")
        if pg.GetBool('AddToActiveContainer',False):
            body = Gui.ActiveDocument.ActiveView.getActiveObject("pdbody")
            part = Gui.ActiveDocument.ActiveView.getActiveObject("part")
            if body:
                body.Group += [a]
            elif part:
                part.Group += [a]
        Gui.Selection.addSelection(a) #select so the user can immediately add a new property
        doc.recompute()
        return

    def IsActive(self):
        if not FreeCAD.ActiveDocument:
            return False
        return True

    def getHelp(self):
        return ["Created with DynamicData (v"+__version__+") workbench.",
                "This is a simple container object built",
                "for holding custom properties."
]

#Gui.addCommand("DynamicDataCreateObject", DynamicDataCreateObjectCommandClass())
####################################################################################
# references

class DeselectableListWidget(QtWidgets.QListWidget):
    """QListWidget subclass to allow clearing all selections by clicking a selected item"""
    def mousePressEvent(self, event):
        item = self.itemAt(event.position().toPoint())

        if (
            event.button() == QtCore.Qt.LeftButton
            and event.modifiers() == QtCore.Qt.NoModifier
            and item is not None
            and item.isSelected()
            and len(self.selectedItems()) == 1
        ):
            self.clearSelection()
            event.accept()
            return

        super().mousePressEvent(event)

class SpecialReferencesDlg(QtWidgets.QDialog):

    BLACKLISTED_PROPERTY_NAMES = ["Label", "Label2", "_ElementMapVersion", "ExpressionEngine",
                                    "Shape", "ShapeMaterial", "Visibility", "Proxy",
                                     "AttacherEngine", "AttacherType", "FuzzyTolerance",
                                     "BaseFeature","AddSubShape","PreviewShape","Suppressed",
                                     "SuppressedShape","_Body","Origin","Tip","_GroupTouched",
                                     "AllowCompound"]
    BLACKLISTED_OBJECT_TYPES = ["Sketcher::SketchObject", "Spreadsheet::Sheet",
                                "App::Origin","App::Line","App::Plane", "App::Point", "App::TextDocument"]

    def __init__(self, parent=None, cmd=None, existing_reference_strings=None, ref_widget=None):
        super().__init__(parent)
        self.cmd = cmd
        self.ref_widget = ref_widget
        #existing references is a list of strings,
        #special_reference_strings in the ReferenceWidget class
        #these are stored in special App::TextDocument objects, one per document
        #named "DynamicDataSpecialReferences"
        self.existing_reference_strings = existing_reference_strings or []
        self.selectedReferences = set(existing_reference_strings or [])

        self.setWindowTitle("Manage special references")
        self.resize(900, 500)

        self.setupUI()
        self.populateObjects()
        self.populateWatchList()

    def setupUI(self):
        layout = QtWidgets.QVBoxLayout(self)
        splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)

        self.objectList = QtWidgets.QListWidget()
        self.propertyList = DeselectableListWidget()
        self.objectList.setSizeAdjustPolicy(
            QtWidgets.QAbstractScrollArea.AdjustToContents)

        self.propertyList.setSizeAdjustPolicy(
            QtWidgets.QAbstractScrollArea.AdjustToContents)

        self.propertyList.itemDoubleClicked.connect(self.onPropertyDoubleClicked)

        self.propertyList.setSelectionMode(
            QtWidgets.QAbstractItemView.ExtendedSelection)

        self.watchWidget = QtWidgets.QWidget()
        self.watchLayout = QtWidgets.QVBoxLayout(self.watchWidget)
        self.help_text = """
What are "Special" references?  These are properties, such as the Length property
of a Pad object, that you have manually added to the references table from this
dialog.  By default the references table only gets populated with properties from
App::VarSet, properties from App::FeaturePython, aliases from spreadsheet, and
contraints from sketch objects.  Generally, the variables you have created yourself
will appear automatically in the table while others, such as the Pad.Length example
from above, are the "Special" references you would need to add here.  If we just
added every property from every object the table would be too cluttered and would
not be as useful.

What are "Hidden" references?  These are references you have elected to hide either
from this dialog or from the references table dialog.  If you wish to later unhide
a hidden reference, you can do that from this dialog simply by unchecking the check-
box in the watchlist, which will replace this text label once it gets populated.
Uncheck the checkbox, and then click the Update watchlist button to remove the
hidden reference from the watchlist.  Checked items in the watchlist get added to
the table either as Special references or as Hidden references.

A special App::TextDocument object named "DynamicDataSpecialReferences" is used to
track these special (and hidden) references.  If you delete that object it will
clear the watchlist of all special and hidden references, but the table will still
contain all of the default references that are automatically added to it.  You may
directly edit that TextDocument.  Format for special references is, one per line,
object name dot property name, e.g. dd.Height.  You can also use object label dot
property name.  To hide an object put the minus sign in front of the object name or
label.  For example, to hide dd.Width you would use: -dd.Width in order make it a
Hidden type.

What are "Component" types?  Some property types have component parts.  For example,
the App::PropertyVector types have subtypes x, y, and z.  If the name of the property
is Center, then you will see in the table 4 references: Center, Center.x, Center.y,
and Center.z.  Center will be either a "Property" type or a "Special" type (if added
from within this dialog) and Center.x, etc. will be a "Component" or "Special" type.

In the table dialog filters section, the Special and Hidden checkboxes have top
priority over the document and object filters and are filtered independently of those
other filters.  This allows you to hide the document and/or object, but still view
the specially filtered references in those documents / objects.

"""
        self.watchLabel = QtWidgets.QLabel("<special references go here>")
        self.watchLayout.addWidget(self.watchLabel)
        self.watchLayout.setContentsMargins(2, 2, 2, 2)
        self.watchLayout.setAlignment(QtCore.Qt.AlignTop)

        self.watchScroll = QtWidgets.QScrollArea()
        self.watchScroll.setWidgetResizable(True)
        self.watchScroll.setWidget(self.watchWidget)

        splitter.addWidget(self.objectList)
        splitter.addWidget(self.propertyList)
        splitter.addWidget(self.watchScroll)

        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        splitter.setStretchFactor(2, 2)

        layout.addWidget(splitter)

        self.applyButton = QtWidgets.QPushButton("Update watchlist")
        self.applyButton.clicked.connect(self.onApply)
        self.applyButton.setToolTip("Adds selected properties to the watchlist as special references\n"
                                    "and removes any unchecked references from the watchlist.  Use\n"
                                     "this to remove hidden references so they are no longer hidden.")

        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok |
                                            QtWidgets.QDialogButtonBox.Cancel)

        buttons.accepted.connect(self.onAccept)
        buttons.rejected.connect(self.reject)

        buttonLayout = QtWidgets.QHBoxLayout()
        buttonLayout.addWidget(buttons)
        buttonLayout.addStretch()
        buttonLayout.addWidget(self.applyButton)
        self.menuButton = QtWidgets.QToolButton()
        self.menuButton.setText("Menu... ")
        self.menuButton.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        self.referencesMenu = QtWidgets.QMenu(self.menuButton)
        self.menuButton.setMenu(self.referencesMenu)

        self.referencesMenu.addAction("Hide selected", self.hideSelected)
        self.referencesMenu.addSeparator()
        self.referencesMenu.addAction("Check all", self.checkAll)
        self.referencesMenu.addAction("Uncheck all", self.uncheckAll)
        self.referencesMenu.addSeparator()
        self.referencesMenu.addAction("Show help text", lambda: self.ref_widget.showHelpText(self.help_text))

        buttonLayout.addWidget(self.menuButton)
        layout.addLayout(buttonLayout)

        self.objectList.currentItemChanged.connect(self.onObjectChanged)

    #menu button
    def hideSelected(self):
        items = self.propertyList.selectedItems()
        prop_names = [item.text() for item in items]
        doc_objs = self.objectList.selectedItems()
        if not doc_objs:
            return
        doc_obj = doc_objs[0].text() #e.g. birdhouse#dd
        toRemove = []
        for prop_name in prop_names:
            refstring = f"{doc_obj}.{prop_name}"
            if refstring in self.selectedReferences:
                toRemove.append(refstring)
            self.selectedReferences.add(refstring.replace("#","#-"))
            self.populateWatchList()
        for tr in toRemove:
            self.selectedReferences.remove(tr)

    def checkAll(self):
        checkboxes = self.findChildren(QtWidgets.QCheckBox)
        for checkbox in checkboxes:
            checkbox.setChecked(True)

    def uncheckAll(self):
        checkboxes = self.findChildren(QtWidgets.QCheckBox)
        for checkbox in checkboxes:
            checkbox.setChecked(False)

    def onPropertyDoubleClicked(self, item):
        reference = item.data(QtCore.Qt.UserRole)
        self.selectedReferences.add(reference)
        self.populateWatchList()

    def populateObjects(self):
        for doc_name in FreeCAD.listDocuments():
            doc = FreeCAD.getDocument(doc_name)
            for obj in doc.Objects:
                if obj.TypeId in self.BLACKLISTED_OBJECT_TYPES:
                    continue
                item = QtWidgets.QListWidgetItem(f"{doc_name}#{obj.Label}")
                item.setData(QtCore.Qt.UserRole, (doc_name, obj.Name))
                self.objectList.addItem(item)
        if self.objectList.count():
            self.objectList.setCurrentRow(0)

    def onObjectChanged(self, current, previous):
        self.propertyList.clear()
        if current is None:
            return
        doc_name, obj_name = current.data(QtCore.Qt.UserRole)
        doc = FreeCAD.getDocument(doc_name)
        obj = doc.getObject(obj_name) if doc else None
        if obj is None:
            return
        for prop in obj.PropertiesList:
            if prop in self.BLACKLISTED_PROPERTY_NAMES:
                continue
            if prop.endswith("_"):
                continue
            #subprops might be full props, too, because the paths returned
            #are a list of components or a singleton list of the original prop
            #e.g. a Vector property returns [Vector, Vector.x, Vector.y, Vector.z]
            #but a Float property returns [Float]
            subprops = self.ref_widget.getPropertyPaths(obj, prop)

            for subprop in subprops:
                reference = f"{doc_name}#{obj_name}.{subprop}"
                item = QtWidgets.QListWidgetItem(subprop)
                item.setData(QtCore.Qt.UserRole, reference)
                item.setSelected(reference in self.selectedReferences)
                self.propertyList.addItem(item)

    def onAccept(self):
        self.onApply()
        self.special_reference_strings = sorted(self.selectedReferences)
        self.accept()

    def onApply(self):
        """just adds selected properties to the watch list"""
        for i in range(self.propertyList.count()):
            item = self.propertyList.item(i)
            if item.isSelected():
                self.selectedReferences.add(item.data(QtCore.Qt.UserRole))
        self.populateWatchList()

    def populateWatchList(self):
        while self.watchLayout.count():
            item = self.watchLayout.takeAt(0)
            if item.widget() and item.widget() != self.watchLabel:
                item.widget().deleteLater()
            self.watchLabel.setVisible(True)
        for reference in sorted(self.selectedReferences):
            doc_name, obj_prop = reference.split("#", 1)
            obj_name, prop_name = obj_prop.split(".", 1)
            doc = FreeCAD.getDocument(doc_name)
            obj = doc.getObject(obj_name) if doc else None
            object_label = obj.Label if obj else obj_name
            xtra = "  (Special)" if not "-" in reference else "  (Hidden)"
            checkbox = QtWidgets.QCheckBox(f"{doc_name}#{object_label}.{prop_name}{xtra}")
            checkbox.setChecked(True)
            checkbox.setProperty("reference", reference)
            checkbox.toggled.connect(self.onWatchChanged)
            self.watchLayout.addWidget(checkbox)
            self.watchLabel.setVisible(False)

    def onWatchChanged(self, checked):
        checkbox = self.sender()
        reference = checkbox.property("reference")
        if checked:
            self.selectedReferences.add(reference)
        else:
            self.selectedReferences.discard(reference)

        #keep the current object's property selection synchronized.
        for i in range(self.propertyList.count()):
            item = self.propertyList.item(i)
            if item.data(QtCore.Qt.UserRole) == reference:
                item.setSelected(checked)
                break
################################################################################

class ReferencesWidget(QtWidgets.QWidget):
    def __init__(self, parent=None, filter_state=None, cmd=None):
        super().__init__(parent)
        self.filter_state = filter_state
        self.NAME_COLUMN = 0
        self.VALUE_COLUMN = 1
        self.EXPRESSION_COLUMN = 2
        self.cmd = cmd
        self.references = [] #list of dictionaries
        self.special_references = [] #list of dictionaries of special references
        self.special_reference_strings = [] #held in various TextDocuments
                                            #"DynamicDataSpecialReferences"
        pg = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/DynamicData")
        self.supportUnnamedConstraints = pg.GetBool("SupportUnnamedConstraints", True)
        self.updateReferences()

        self.mainLayout = QtWidgets.QVBoxLayout(self)
        self.mainLayout.setContentsMargins(6, 6, 6, 6)

        #toolbar

        self.toolbarLayout = QtWidgets.QHBoxLayout()

        self.filterButton = QtWidgets.QCheckBox("Filters")
        self.filterButton.setCheckable(True)
        self.filterButton.setChecked(False)
        self.filterButton.toggled.connect(self.toggleFilters)

        self.toolbarLayout.addWidget(self.filterButton)

        self.specialButton = QtWidgets.QPushButton("Special references...")
        self.specialButton.clicked.connect(self.specialButtonClicked)
        self.toolbarLayout.addWidget(self.specialButton)

        self.hideButton = QtWidgets.QPushButton("Hide selected rows")
        self.hideButton.clicked.connect(self.hideButtonClicked)
        self.toolbarLayout.addWidget(self.hideButton)

        self.menuButton = QtWidgets.QToolButton()
        self.toolbarLayout.addWidget(self.menuButton)
        self.menuButton.setText("Menu... ")
        self.menuButton.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        self.referencesMenu = QtWidgets.QMenu(self.menuButton)
        self.menuButton.setMenu(self.referencesMenu)

        self.referencesMenu.addAction("Hide selected", self.hideButtonClicked)
        self.referencesMenu.addAction("Unhide selected", self.unhideSelected)
        self.referencesMenu.addAction("Send selected to report view (CSV)", self.toCSV)
        self.referencesMenu.addAction("Send selected to report view (detailed)", self.detailed)

        self.help_text = """
What are references?  References are properties, aliases, and named constraints in
open documents.  If type is "Alias" it means it came from a spreadsheet object.  If
type is "Constraint" it means it came from a Sketch object.  If type is "Property"
it is a dynamic property that came from a dd object (or other of the same object
type of App::FeaturePython) or a VarSet object.  If type is "Special" it means it
was specially added to the references table by the user in the Special references
dialog.  If type is "Source" it means it's a reference that is the source object of
some dependency based on a bound expression that wasn't already included as one of
the other types listed above.  "Hidden" types are those that the user has hidden
using the Hide selected button here or in the Special references dialog.  Note that
Hidden and Source reference types are filtered independently of other filters.

Double click the value field to edit the value unless there is an expression already
set for the reference, in which case the value field will be readonly.  Also, aliases
can only be edited via the expression field, so their value field is always readonly.

The tooltips for the name fields show the dependencies that are using this reference.
The tooltips for the other fields sometimes include some useful unit conversions.

"""
        self.referencesMenu.addAction("Show help text", lambda: self.showHelpText(self.help_text))
        self.toolbarLayout.addStretch()
        self.mainLayout.addLayout(self.toolbarLayout)

        #filters

        self.filterWidget = QtWidgets.QWidget()
        self.filterLayout = QtWidgets.QHBoxLayout(self.filterWidget)
        self.filterLayout.setContentsMargins(0, 0, 0, 0)

        self.typeGroup = None
        self.documentGroup = None
        self.objectGroup = None
        self.createFilterGroups()

        #splitter

        self.splitter = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        self.splitter.addWidget(self.filterWidget)
        self.filterWidget.hide()

        #table

        self.table = QtWidgets.QTableView()
        self.table.doubleClicked.connect(self.onItemDoubleClicked)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.SelectedClicked)
        self.table.verticalHeader().hide()
        self.table.setSortingEnabled(True)
        self.splitter.addWidget(self.table)

        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)

        self.mainLayout.addWidget(self.splitter)

        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)

        self.table.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        self.table.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        header.setStretchLastSection(False)

        self.model = QtGui.QStandardItemModel(self)
        self.model.itemChanged.connect(self.onItemChanged)
        self.headers = ["Name", "Value", "Expression","Object", "Document", "Type",]
        self.model.setHorizontalHeaderLabels(self.headers)

        self.table.setModel(self.model)

        header.setSectionResizeMode(self.VALUE_COLUMN, QtWidgets.QHeaderView.Interactive)
        self.table.setColumnWidth(self.VALUE_COLUMN, 180)
        header.setSectionResizeMode(self.EXPRESSION_COLUMN, QtWidgets.QHeaderView.Interactive)
        self.table.setColumnWidth(self.EXPRESSION_COLUMN, 180)
        self.applyFilters()
        self.table.sortByColumn(0, QtCore.Qt.AscendingOrder)

    def showHelpText(self, txt):
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("References help")
        dlg.resize(600, 450)

        layout = QtWidgets.QVBoxLayout(dlg)
        browser = QtWidgets.QTextBrowser(dlg)
        browser.setText(txt)
        layout.addWidget(browser)

        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close,
                                                parent=dlg)
        buttons.rejected.connect(dlg.reject)
        layout.addWidget(buttons)

        dlg.exec()
    # --------------------------------------------------
    # Filter groups
    # --------------------------------------------------

    def createFilterGroups(self):

        types = {}
        documents = {}
        objects = {}

        for ref_dict in self.references:
            if not ref_dict:
                continue

            # Type
            key = ref_dict["type_filter_key"]
            types[key] = ref_dict["type"]

            # Document
            key = ref_dict["document_filter_key"]
            documents[key] = self.getDisplayName(ref_dict["document"])

            # Object
            key = ref_dict["object_filter_key"]
            objects[key] = self.getDisplayName(ref_dict["object"])

        self.typeGroup = self.createFilterGroup("Type",
                        [(label, key) for key, label in types.items()])

        self.documentGroup = self.createFilterGroup("Document",
                        [(label, key) for key, label in documents.items()])

        self.objectGroup = self.createFilterGroup("Object",
                        [(label, key) for key, label in objects.items()])

        self.filterLayout.addWidget(self.typeGroup)
        self.filterLayout.addWidget(self.documentGroup)
        self.filterLayout.addWidget(self.objectGroup)

        self.pruneFilterState()

        for group_scroll in (self.typeGroup, self.documentGroup, self.objectGroup):
            self.updateAllCheckbox(group_scroll.group)

    def getDisplayName(self, value):
        if value is None:
            return ""
        if isinstance(value, str):
            return value
        return getattr(value, "Label", str(value))

    def clearFilterGroups(self):

        for group_scroll in (self.typeGroup, self.documentGroup, self.objectGroup):
            self.filterLayout.removeWidget(group_scroll)
            group_scroll.deleteLater()

        self.typeGroup = None
        self.documentGroup = None
        self.objectGroup = None

    def rebuild(self):
        self.updateReferences()
        self.clearFilterGroups()
        self.createFilterGroups()
        self.applyFilters() #rebuilds table

    def createFilterGroup(self, title, items):
        group = QtWidgets.QGroupBox(title)
        layout = QtWidgets.QVBoxLayout(group)
        group.allCheckbox = QtWidgets.QCheckBox("All")
        group.allCheckbox.setChecked(True)
        layout.addWidget(group.allCheckbox)
        group.checkboxes = []

        for item in items:
            label, filter_key = item
            checkbox = QtWidgets.QCheckBox(label)
            checkbox.setObjectName(f"{label}_checkbox")
            checkbox.setProperty("filter_key", filter_key)
            checkbox.setChecked(filter_key not in self.filter_state)

            layout.addWidget(checkbox)
            group.checkboxes.append(checkbox)
            checkbox.toggled.connect(lambda checked, g=group, cb=checkbox:
                                self.onFilterChanged(g, cb, checked))

        group.allCheckbox.toggled.connect(lambda checked, g=group:
                                self.setGroupChecks(g, checked))

        layout.addStretch()
        scroll = QtWidgets.QScrollArea()
        scroll.setWidget(group)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        scroll.group = group
        return scroll

    def setGroupChecks(self, group, checked):
        for checkbox in group.checkboxes:
            checkbox.blockSignals(True)
            checkbox.setChecked(checked)
            checkbox.blockSignals(False)
            filter_key = checkbox.property("filter_key")
            if checked:
                self.filter_state.discard(filter_key)
            else:
                self.filter_state.add(filter_key)

        self.applyFilters()

    def updateAllCheckbox(self, group):
        allChecked = all(checkbox.isChecked() for checkbox in group.checkboxes)
        group.allCheckbox.blockSignals(True)
        group.allCheckbox.setChecked(allChecked)
        group.allCheckbox.blockSignals(False)

    def onFilterChanged(self, group, checkbox, checked):
        filter_key = checkbox.property("filter_key")
        if checked:
            self.filter_state.discard(filter_key)
        else:
            self.filter_state.add(filter_key)

        self.updateAllCheckbox(group)
        self.applyFilters()

    def toggleFilters(self, visible):
        self.filterWidget.setVisible(visible)

    def pruneFilterState(self):
        available_keys = set()

        for group_scroll in (self.typeGroup, self.documentGroup, self.objectGroup):
            for checkbox in group_scroll.group.checkboxes:
                available_keys.add(checkbox.property("filter_key"))

        self.filter_state.intersection_update(available_keys)

    # --------------------------------------------------
    # Reference dictionary
    # --------------------------------------------------

    def makeDictionary(
        self,
        name=None,
        ref_type=None,
        document=None,
        obj=None,
        value=None,
        expression=None,
        dependencies=None
    ):
        """dependencies will be a list of tuples, each tuple consisting of an object and
        a list of tuples, each of these tuples being the property name and expression
        referencing this property/alias/constraint

        example: the property dd.Length is referenced by a sketch's named constraint 'Length',
        and by a spreadsheet's alias named 'int_times_length' and twice by a Part::Box in its
        'Length' property and a custom property added to it named 'Volume':

        [
        (<Sketcher::SketchObject>,[('Length','dd.Length']),
        (<Sheet Object>, ['(int_times_length','dd.Length * row_1_col_a']),
        (<Part::Box>, [('Length','dd.Length'), ('Volume','dd.Length * Height * Width')])
        ]

        Note: if the expression is to be parsed with obj.evalExpression(), then obj needs to be
        the dependent object because some of the references are local to that object.  In the example
        above Height and Width are properties of the Box, so the dd object will not be able to
        successfully evaluate 'dd.Length * Height * Width', but Box will be able to.

        """
        document_key = document.Name
        object_key = obj.Name

        ref_dict = {
            "type": ref_type,
            "document": document,
            "object": obj,
            "name": name,
            "value": value,
            "expression": expression,
            "dependencies": (dependencies if dependencies is not None else []),
            "document_key": document_key,
            "object_key": object_key,
            "type_filter_key": f"type:{ref_type}",
            "document_filter_key": (f"document:{document_key}"),
            "filter_key": (f"{document_key}#{object_key}.{name}"),
            "object_filter_key": (f"object:{document_key}#{object_key}")
        }

        return ref_dict

    def updateTextDocuments(self):
        """Create/update TextDocument objects in open documents with the
        list of strings holding all special references.  This writes the documents

        We fully qualify the reference_strings in memory with the document names
        and # pound symbol as in docname#objname.propname, but in the text documents
        we do not include the document name, so the form there is objname.propname
        note that we don't need the docname there since only objects in the document
        are going to be in the text document, each document getting its own textdoc

        The main purpose is to allow unnamed documents to work and not breaking the
        references after saving with a different filename.

        """
        doc_names = FreeCAD.listDocuments()

        for doc_name in doc_names:
            doc = FreeCAD.getDocument(doc_name)

            refs = [sr_string for sr_string in self.special_reference_strings
                if sr_string.startswith(f"{doc.Name}#")]

            td = doc.getObject("DynamicDataSpecialReferences")
            if not refs:
                if td:
                    doc.removeObject("DynamicDataSpecialReferences")
            else:
                if not td:
                    td = doc.addObject("App::TextDocument","DynamicDataSpecialReferences")

                #strip refs of filename# bit, leaving only objname.propname
                #each document gets its own TextDocument, so no need to fully resolve doc name
                stripped_refs = [ref.partition("#")[2] for ref in refs]
                td.Text = "\n".join(stripped_refs)
            doc.recompute()

    def toCSV(self):
        """send selected rows from the table to the report view in csv format"""
        pg = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Spreadsheet")
        separator = pg.GetString("ImportExportDelimiter","tab")
        separator = "\t" if separator == "tab" else separator
        rows = sorted(self.table.selectionModel().selectedRows(),
                        key=lambda index: index.row())
        csv = ""
        for h in self.headers:
            csv += f"{h}{separator}"
        csv = f"{csv[:-1]}\n"

        for index in rows:
            ref_dict = self.table.model().data(index, QtCore.Qt.UserRole)
            for ii in range(0, len(self.headers)):
                text = self.table.model().data(index.siblingAtColumn(ii),
                                QtCore.Qt.ItemDataRole.DisplayRole) or ""
                if text.startswith("create(") or text.startswith("list(") \
                            or text.startswith("tuple("):
                    text = "=" + text
                csv += f"{text}{separator}"
            csv = f"{csv[:-1]}\n"
        FreeCAD.Console.PrintMessage(f"\n{csv}")

    def detailed(self):
        """send selected rows from the table to the report view in a detailed
           printable format"""
        rows = sorted(self.table.selectionModel().selectedRows(),
                        key=lambda index: index.row())
        model = self.table.model()
        msg = "\n"
        for index in rows:
            ref_dict = self.table.model().data(index, QtCore.Qt.UserRole)
            name = ref_dict["name"]
            value = ref_dict["value"]
            formatted_string = self.formatValue(ref_dict)
            value_string = str(value)
            doc = ref_dict["document"]
            obj = ref_dict["object"]
            expression = ref_dict["expression"]
            ref_type = ref_dict["type"]
            dependencies = self.dependenciesToTipString(ref_dict)
            conversions = self.getValueAs(value)
            ptype = obj.getTypeIdOfProperty(name) if hasattr(obj, "getTypeIdOfProperty") \
                    and hasattr(obj, name) else None

            msg += f"Name: {name}, Object: {obj.Label}, Document: {doc.Name},\n"
            msg += f"Value: {value_string}, Formatted: {formatted_string}, Ref type: {ref_type}\n"
            msg += f"Expression: {expression}\n" if expression else ""
            msg += f"Property type: {ptype}\n" if ptype else ""
            msg += f"{conversions}\n"
            msg += f"{dependencies}\n" if dependencies else ""
            msg += "\n"

        FreeCAD.Console.PrintMessage(msg)

    def unhideSelected(self):
        rows = sorted(self.table.selectionModel().selectedRows(),
                        key=lambda index: index.row())

        model = self.table.model()
        removed = []
        for index in rows:
            docName = model.data(index.siblingAtColumn(4))
            ref_dict = self.table.model().data(index, QtCore.Qt.UserRole)
            srs_hidden = f"{docName}#-{ref_dict["object"].Name}.{ref_dict["name"]}"
            srs = srs_hidden.replace("-","")
            if srs_hidden in self.special_reference_strings:
                self.special_reference_strings.remove(srs_hidden)
                removed.append(srs_hidden)
                if ref_dict["type"] == "Special":
                    self.special_reference_strings.append(srs)

            else:
                FreeCAD.Console.PrintMessage(f"DD references: {srs_hidden} not found in special reference strings.\n")

        if removed:
            self.special_reference_strings = list(set(self.special_reference_strings))
            self.updateTextDocuments()
            self.updateReferences()
            self.applyFilters()
            FreeCAD.Console.PrintMessage(f"DD references: removed {removed} from hidden.")


    def hideButtonClicked(self, checked=False):
        rows = sorted(self.table.selectionModel().selectedRows(),
                        key=lambda index: index.row())

        model = self.table.model()

        for index in rows:
            # name = model.data(index.siblingAtColumn(0))
            # value = model.data(index.siblingAtColumn(1))
            # expression = model.data(index.siblingAtColumn(2))
            # objLabel = model.data(index.siblingAtColumn(3))
            docName = model.data(index.siblingAtColumn(4))
            # refType = model.data(index.siblingAtColumn(5))
            ref_dict = self.table.model().data(index, QtCore.Qt.UserRole)
            if ref_dict["name"].startswith("Constraints["):
                FreeCAD.Console.PrintNotification(f"DD: Not hiding {ref_dict['name']}, cannot hide unnamed constraints.  Turn them off in settings and restart the references widget to disable them.\n")
                continue

            srs_hidden = f"{docName}#-{ref_dict["object"].Name}.{ref_dict["name"]}"
            srs = srs_hidden.replace("-","")
            if srs in self.special_reference_strings:
                self.special_reference_strings[special_reference_strings.index(srs)] = srs_hidden
            else:
                self.special_reference_strings.append(srs_hidden)
            self.special_reference_strings = list(set(self.special_reference_strings))


        self.updateTextDocuments()
        self.updateReferences()
        self.applyFilters()
        #allow some time for the Hidden checkbox to be created, and then ensure it is unchecked
        QtCore.QTimer.singleShot(2000, lambda:
                self.findChild(QtWidgets.QCheckBox,"Hidden_checkbox").setChecked(False))

    def specialButtonClicked(self, checked=False):
        dlg = SpecialReferencesDlg(parent=self, cmd=self.cmd,
             existing_reference_strings=self.special_reference_strings, ref_widget=self)

        if dlg.exec():
            if bool(sorted(dlg.selectedReferences) !=
                    sorted(self.special_reference_strings)):

                self.special_reference_strings = dlg.selectedReferences
                self.updateTextDocuments()
                self.updateReferences()

    def getPropDict(self, obj, name, requireDependencies=False):
        if not hasattr(obj, name.split(".", 1)[0]):
            return None
        value = obj.evalExpression(name)
        expression = ""
        expr_eng = obj.ExpressionEngine
        for expr in expr_eng: # tuple in the form of (prop_name, expression)
            if name == expr[0] or f".{name}" == expr[0]:
                expression = expr[1]
                break
        dependencies = [(o, self.isDependencyLinkedToThisProperty(obj, name, o))
            for o in obj.InList + [obj] if self.isDependencyLinkedToThisProperty(obj, name, o)]
        if "." in name:
            type_string = "Component"
        else:
            type_string = "Property"
        if not dependencies and requireDependencies:
            return None
        return self.makeDictionary(name, type_string, obj.Document, obj, value, expression, dependencies)

    def getPropertyPaths(self, obj, prop):
        """Expand compound properties into individual reference paths."""
        type_id = obj.getTypeIdOfProperty(prop)
        paths = {
            "App::PropertyVector": ["x", "y", "z"],
            "App::PropertyVectorDistance": ["x", "y", "z"],
            "App::PropertyDirection": ["x", "y", "z"],
            "App::PropertyPosition": ["x", "y", "z"],
            "App::PropertyPlacement": [
                "Base.x", "Base.y", "Base.z","Rotation.Angle", "Rotation.Axis.x",
                "Rotation.Axis.y", "Rotation.Axis.z", "Rotation.Q"],
            "App::PropertyRotation": ["Angle", "Axis.x", "Axis.y", "Axis.z","Q"],
            "App::PropertyMatrix": ["A11", "A12", "A13", "A14",
                                    "A21", "A22", "A23", "A24",
                                    "A31", "A32", "A33", "A34",
                                    "A41", "A42", "A43", "A44"],}

        if type_id in paths:
            return [prop]+[f"{prop}.{path}" for path in paths[type_id]]

        return [prop]

    def getValueAs(self, quantity):
        """here we create unit conversions to go into tooltips, which we
        return as a newline delimited string, e.g. "25.4 mm\n1.0 in\n" """

        def fahr(): return (quantity.Value - 273.15) * 9 / 5 + 32
        def cel(): return quantity.Value - 273.15
        def toDMS(value): #degree, minutes, seconds for angles
            sign = "-" if value < 0 else ""
            total_seconds = round(abs(value) * 3600, 6)
            degrees, remainder = divmod(total_seconds, 3600)
            minutes, seconds = divmod(remainder, 60)
            return f"{sign}{int(degrees)}° {int(minutes)}' {seconds:.6f}\""

        if not hasattr(quantity,"Unit"):
            return ""
        unitType = quantity.Unit.Type
        try:
            unitString = quantity.UserString.split(" ",1)[1]
        except IndexError:
            unitString = quantity.UserString

        units = {
            "Acceleration": ["mm/s^2", "m/s^2", "ft/s^2", "in/s^2", "mph/s", "mph/h", "ft/min/s", {"g": lambda: quantity.Value / 9806.65}],
            "AmountOfSubstance": ["mmol", "mol"],
            "Angle": ["deg", "rad", "gon", {"DMS": lambda: toDMS(quantity.Value)}],
            "Area": ["in^2", "mm^2", "m^2", "km^2", "ft^2","yd^2", "mi^2",
                        {"acre": lambda: quantity.Value / 4046856422.4},
                        {"hectare": lambda: quantity.Value / 100000000},
                        {"square rod": lambda: quantity.Value / 25529258.4}],
            "CurrentDensity": ["A/mm^2", "A/cm^2", "A/m^2"],
            "Density": ["kg/m^3", "g/cm^3", "g/mm^3"],
            "DissipationRate": ["W/kg"],
            "DynamicViscosity": ["Pa*s", "MPa*s"],
            "ElectricCharge": ["C"],
            "ElectricCurrent": ["mA", "A", "kA", "MA"],
            "ElectricPotential": ["mV", "V", "kV"],
            "ElectricalCapacitance": ["pF", "nF", "uF", "mF", "F"],
            "ElectricalConductance": ["uS", "mS", "S", "kS", "MS"],
            "ElectricalConductivity": ["uS/mm", "mS/mm", "S/mm", "kS/mm", "MS/mm"],
            "ElectricalInductance": ["nH", "uH", "mH", "H"],
            "ElectricalResistance": ["Ohm", "kOhm", "MOhm"],
            "Force": ["mN", "N", "kN", "MN", "lbf"],
            "Frequency": ["Hz", "kHz", "MHz", "GHz", "THz", {"CPM / BPM": lambda: quantity.Value * 60}],
            "HeatFlux": ["W/m^2"],
            "InverseArea": ["1/m^2", "1/mm^2", "km/l",
                            {"MPG (US)": lambda: quantity.Value * 3785411.784 / 1609344},
                            {"MPG (Imperial)": lambda: quantity.Value * 4546090 / 1609344}],
            "InverseLength": ["1/m", "1/mm"],
            "InverseVolume": ["1/m^3", "1/mm^3"],
            "KinematicViscosity": ["mm^2/s", "m^2/s"],
            "Length": ["nm", "um", "mm", "cm", "m", "km", "thou", "in", "ft", "yd", "mi",
                        {"rod":lambda: quantity.Value / 5029.2}],
            "LuminousIntensity": ["cd"],
            "MagneticFieldStrength": ["A/m"],
            "MagneticFlux": ["Wb"],
            "MagneticFluxDensity": ["G", "T"],
            "Mass": ["ug", "mg", "g", "kg", "t", "oz", "lbm", "st",
                        {"US cwt": lambda: quantity.Value / 45.359237},
                        {"Imperial cwt": lambda: quantity.Value / 50.80234544},
                        {"US short ton": lambda: quantity.Value / 907.18474},
                        {"Imperial long ton": lambda: quantity.Value / 1016.0469088}],
            "Moment": ["mJ", "J", "kJ", "eV", "keV", "MeV", "kWh", "Ws", "VAs", "CV", "cal", "kcal","N*m"],
            "Power": ["W", "kW", {"mW": lambda: quantity.Value / 1e3},
                        {"MW": lambda: quantity.Value / 1e12},
                        {"GW": lambda: quantity.Value / 1e15},
                        {"hp": lambda: quantity.Value / (745.699872 * 1e6)},
                        {"PS": lambda: quantity.Value / (735.49875 * 1e6)},
                        {"BTU/h": lambda: quantity.Value / 293071.07},
                        {"ton (refrigeration)": lambda: quantity.Value / (3516.85284 * 1e6)}],
            "Pressure": ["Pa", "kPa", "MPa", "GPa", "uTorr", "mTorr", "Torr", "psi", "ksi",
                            {"Blood pressure (mmHg)": lambda: quantity.Value / 0.133322387415},
                            "lbf/in^2", "N/mm^2"],
            "SpecificEnergy": ["J/kg", "kJ/kg"],
            "SpecificHeat": ["J/(kg*K)", "kJ/(kg*K)", "J/(g*K)", {"BTU/(lbm*°F)": lambda: quantity.Value / 4186800000}],
            "Stiffness": ["N/m", "kN/m", "lbf/in","lbf/ft"],
            "Temperature": ["uK", "mK", "K", {"°F": fahr}, {"°C": cel}],
            "ThermalConductivity": ["W/(m*K)", {"BTU/(h*ft*°F)": lambda: quantity.Value / 1.730735}],
            "ThermalExpansionCoefficient": ["1/K",{"1/°C": lambda: quantity.Value},
                                            {"1/°F": lambda: quantity.Value / 1.8}],
            "ThermalTransferCoefficient": ["W/(m^2*K)", {"BTU/(h*ft^2*°F)": lambda: quantity.Value / 5.678263341}],
            "TimeSpan": ["s", "min", "h", {"days":lambda: quantity.Value / 60 / 60 / 24},
                                        {"years":lambda: quantity.Value / 31557600 }],
            "Velocity": ["mph", "km/h", "mm/s", "m/s", "in/s", "ft/s"],
            "Volume": ["ml", "l", "cft", "mm^3", "in^3",
                        {"US tsp": lambda: quantity.Value / 4928.92159375},
                        {"US tbsp": lambda: quantity.Value / 14786.76478125},
                        {"US fl oz": lambda: quantity.Value / 29573.5295625},
                        {"US cup": lambda: quantity.Value / 236588.2365},
                        {"US pint": lambda: quantity.Value / 473176.473},
                        {"US quart": lambda: quantity.Value / 946352.946},
                        {"US gal": lambda: quantity.Value / 3785411.784},
                        {"Imperial gal": lambda: quantity.Value / 4546090},
                        {"bbl (oil)": lambda: quantity.Value / 158987294.928},
                        {"yd^3": lambda: quantity.Value / 764554857.984},
                        {"acre-ft": lambda: quantity.Value / 1233481837000}],
            "VolumeFlowRate": ["mm^3/s", "ml/s", "l/s", "m^3/s", "l/min",{"US GPM": lambda: quantity.Value * 60 / 3785411.784,},
                                                                {"Imperial GPM": lambda: quantity.Value * 60 / 4546090}],
            "deg/s": ["deg/s","rad/s",{"RPM":lambda: quantity.Value / 360 * 60}], #angular velocity
            "kg/mm": ["kg/m","lbm/ft"], #linear density
            "deg/s^2": ["rad/s^2",{"RPM/s": lambda: quantity.Value / 6}], #angular acceleration
        }
        if not unitType in units:
            unitType = unitString
        ret = f"{unitType}: useful conversions:\n"
        if unitType in units:
            for unit in units[unitType]:
                if isinstance(unit, dict):
                    for k,v in unit.items():
                        ret += f"   {v()} {k} (unsupported unit)\n"
                else:
                    try:
                        ret += f"   {quantity.getValueAs(unit)} {unit}\n"
                    except Exception as exc:
                        FreeCAD.Console.PrintCritical(f"{exc}: {unit} {unitType}\n")
                        continue
        else:

            return f"No supported conversions for {unitString}\n"
        return ret

    def getPropertyReferences(self):
        """dynamic properties from App::FeaturePyton objects and VarSet objects only here"""
        docs = FreeCAD.listDocuments()
        objs = [o for doc in docs for o in FreeCAD.getDocument(doc).Objects
            if bool(o.isDerivedFrom("App::FeaturePython") or o.isDerivedFrom("App::VarSet"))]

        props = [(o, path) for o in objs for p in o.PropertiesList
            if self.cmd.isDynamic(o, p) for path in self.getPropertyPaths(o, p)]

        prop_dicts = []
        for obj, name in props:
            prop_dict = self.getPropDict(obj, name)
            if prop_dict:
                prop_dicts.append(prop_dict)

        return prop_dicts

    def getConstraints(self, sketch):
        supportNonDriving = True
        constraints=[]
        for ii,con in enumerate(sketch.Constraints):
            if bool(not con.Name and not self.supportUnnamedConstraints) or con.Name[-1:]=='_':
                continue
            if not con.Driving and not supportNonDriving:
                continue
            conName = f"Constraints.{con.Name}" if con.Name else f"Constraints[{ii}]"
            expr = self.getSketchExpression(sketch, con.Name) if con.Name else \
                                self.getSketchExpression(sketch, f"{conName}")
            value = sketch.evalExpression(conName)
            if not hasattr(value,"Unit") or value.Unit.Type != "Length":
                continue
            # print(f"expr = {expr}, sketch.Label = {sketch.Label}, con.Name = {con.Name}")
            constraints.append({'expression': expr, 'constraintName': \
                            conName.replace("Constraints.",""), 'value': value,\
                            'constraintType':con.Type,'sketchLabel':sketch.Label, \
                            'sketch':sketch, 'driving': con.Driving})
        return constraints

    def getSketchDict(self, sketch, con, requireDependencies=False):
        propertyType = "Length"
        value = con['value']
        obj = con['sketch']
        name = con['constraintName']
        expression = con['expression']
        dependencies = [(o, self.isDependencyLinkedToThisProperty(obj, name, o))
            for o in obj.InList + [obj] if self.isDependencyLinkedToThisProperty(obj, name, o)]
        sketch_dict = self.makeDictionary(name, "Constraint", obj.Document, obj, value, expression, dependencies)
        if requireDependencies and not dependencies:
            return None
        return sketch_dict

    def getSketchDicts(self, sketch, requireDependencies=False):
        constraints = self.getConstraints(sketch)
        sketch_dicts = []
        for con in constraints:
            sketch_dict = self.getSketchDict(sketch, con, requireDependencies)
            if sketch_dict:
                sketch_dicts.append(sketch_dict)
        return sketch_dicts

    def getSketchReferences(self):
        """get the named constraints from all the sketches in all the open documents"""
        docs = FreeCAD.listDocuments()
        sketches = [o for doc in docs for o in FreeCAD.getDocument(doc).Objects
            if o.isDerivedFrom("Sketcher::SketchObject")]

        sketch_dicts = []
        for sketch in sketches:
            sketch_dicts.extend(self.getSketchDicts(sketch))

        return sketch_dicts

    def isDependencyLinkedToThisProperty(self, obj, propertyName, dependencyObject):
        """check if a given property, alias, or constraint is linked by the
        dependency object.  propertyName can be a property name, alias, or constraint name.
        obj is the container of the property, alias, or constraint.

        returns a list of strings or [] because the same property might be
        referenced multiple times by the same object.
        """
        expressions = []
        def containsToken(expression, token):
            if not expression or not token:
                return False
            #take advantage of how the expression engine neatly formats all
            #expressions with each token always delimited by either a space or
            #a single quote character rather than relying on string is in other
            #string type comparisons, which might return false positive substrings
            pattern = rf"(?<!\w){re.escape(token)}(?!\w)"
            return re.search(pattern, expression) is not None

        def is_linked(expression):
            return (containsToken(expression, propertyName)
                    and bool(containsToken(expression, obj.Name)
                    or containsToken(expression, obj.Label)
                    or obj == dependencyObject))

        if dependencyObject.isDerivedFrom("Spreadsheet::Sheet"):
            aliases = self.getAliases(dependencyObject)
            for alias in aliases:
                expression = self.getSSExpression(dependencyObject, alias, aliases)
                if is_linked(expression):
                    expressions.append((alias, expression))
        elif dependencyObject.isDerivedFrom("Sketcher::SketchObject"):
            cons = self.getConstraints(dependencyObject)
            for con in cons:
                expression = con['expression']
                if is_linked(expression):
                    expressions.append((con['constraintName'],expression))
        else:
            expr_eng = dependencyObject.ExpressionEngine
            for expr in expr_eng:  # tuple: (prop_name, expression)
                if is_linked(expr[1]):
                    expressions.append(expr)
        return expressions

    def getSketchExpression(self, sketch, constraintName):
        """Check if sketch.Constraints.constraintName has an expression, if not return None"""
        for name, value in sketch.ExpressionEngine:
            if name.endswith(constraintName):
                return value
        return None

    def getSSExpression(self, sheet, alias, aliases):
        """Get the expression if there is one else return None"""
        cell = sheet.getCellFromAlias(alias)
        contents = sheet.getContents(cell)

        if not contents.startswith("="):
            return None #not an expression

        #remove the '='
        expression = contents[1:].strip()
        return expression

    def getAliases(self, sheet):
        aliases = []
        for line in sheet.cells.Content.splitlines():
            if "<Cells Count=" in line or "</Cells>" in line:
                continue
            if not "alias=" in line:
                continue
            idx = line.find("alias=\"")+len("alias=\"")
            idx2 = line.find("\"",idx)
            if not line[idx:idx2][-1] == "_": #skip aliases that end in an underscore
                aliases.append(line[idx:idx2])
            else:
                FreeCAD.Console.PrintWarning('DynamicData: skipping alias \"'+line[idx:idx2]+'\" because it ends in an underscore (_).\n')
        return aliases

    def getSpreadsheetDict(self, sheet, alias, aliases, requireDependencies=False):
        if sheet.getCellFromAlias(alias):
            value = sheet.getContents(sheet.getCellFromAlias(alias))
            type = "Alias"
            name = alias
            obj = sheet
            expression = self.getSSExpression(sheet, alias, aliases)

            dependencies = [(o,self.isDependencyLinkedToThisProperty(sheet, name, o)) for o in obj.InList + [obj]
                                if self.isDependencyLinkedToThisProperty(sheet, name, o)]
            if requireDependencies and not dependencies:
                return None
            return self.makeDictionary(name, type, sheet.Document, sheet, value, expression, dependencies)


    def getSpreadsheetReferences(self):
        """returns a list of reference dictionaries"""
        sheet_dicts = []

        docs = FreeCAD.listDocuments()
        sheets = [o for doc in docs for o in FreeCAD.getDocument(doc).Objects
                    if o.isDerivedFrom("Spreadsheet::Sheet")]

        for sheet in sheets:
            aliases = self.getAliases(sheet)
            for alias in aliases:
                sd = self.getSpreadsheetDict(sheet, alias, aliases)
                if sd:
                    sheet_dicts.append(self.getSpreadsheetDict(sheet, alias, aliases))

        return sheet_dicts

    def getSpecialReferences(self):
        """Special references can be selected by the user in the Add references dialog
           or they can also be references the user wants to hide and has hidden within
           the references widget"""

        doc_names = FreeCAD.listDocuments()
        docs = [FreeCAD.getDocument(d) for d in doc_names]
        special_dicts = []
        invalid_refs = []
        self.special_reference_strings = []

        for doc in docs:
            td = doc.getObject("DynamicDataSpecialReferences")

            if td is None:
                continue

            #fully qualify reference strings by prepending docname#
            self.special_reference_strings.extend(f"{doc.Name}#{line.strip()}"
                        for line in td.Text.splitlines() if line.strip())

        for sr in self.special_reference_strings:
            isHidden = False
            special_dict = None
            doc_name, sep, obj_prop_name = sr.partition("#")

            if not sep:
                doc_name = FreeCAD.ActiveDocument.Name
                obj_prop_name = sr

            obj_name, prop_name = obj_prop_name.split(".", 1)
            try:
                doc = FreeCAD.getDocument(doc_name)
            except NameError as ne:
                FreeCAD.Console.PrintNotification(f"DD: Cannot find document {doc_name}. "
                      f"File might not be open yet.  Skipping special reference: {sr}")
                continue
            if obj_name.startswith("-"):
                obj_name = obj_name.replace("-","")
                isHidden = True
            obj = doc.getObject(obj_name)

            if obj is None:
                matches = doc.getObjectsByLabel(obj_name)
                if not matches:
                    continue
                obj = matches[0]
            if obj.isDerivedFrom("Sketcher::SketchObject"):
                constraints = self.getConstraints(obj)
                for con in constraints:
                    if con["constraintName"] == prop_name:
                        special_dict = self.getSketchDict(obj, con)
                        break
            elif obj.isDerivedFrom("Spreadsheet::Sheet"):
                special_dict = self.getSpreadsheetDict(obj, prop_name, self.getAliases(obj))
            else:
                special_dict = self.getPropDict(obj, prop_name)

            if special_dict:
                special_dict["type"] = "Special" if not isHidden else "Hidden"
                special_dict["type_filter_key"] = "type:Special" if not isHidden else "type:Hidden"
                special_dicts.append(special_dict)
            else:
                invalid_refs.append(sr)

        if invalid_refs:
            invalid_set = set(invalid_refs)

            self.special_reference_strings = [
                sr for sr in self.special_reference_strings
                if sr not in invalid_set
            ]

            self.updateTextDocuments()

            FreeCAD.Console.PrintUserWarning("DD: Removed missing special references:\n"
                                        + "".join(f"  {sr}\n" for sr in invalid_refs))
        return special_dicts

    def getSourceReferences(self):
        """Source references are any property, alias, or named constraint that is a dependency
           of another object via expression linking"""
        doc_names = FreeCAD.listDocuments()
        docs = [FreeCAD.getDocument(d) for d in doc_names]
        source_dicts = []
        sketch_dicts = []
        spreadsheet_dicts = []
        property_dicts = []

        for doc in docs:
            for obj in doc.Objects:
                if obj.isDerivedFrom("Sketcher::SketchObject"):
                    sketch_dicts.extend(self.getSketchDicts(obj, True))
                elif obj.isDerivedFrom("Spreadsheet::Sheet"):
                    aliases = self.getAliases(obj)
                    for alias in aliases:
                        sd = self.getSpreadsheetDict(obj, alias, aliases, True)
                        if sd:
                            spreadsheet_dicts.append(sd)
                elif hasattr(obj, "PropertiesList") and hasattr(obj, "ExpressionEngine"):
                    for prop_name in obj.PropertiesList:
                        pd = self.getPropDict(obj, prop_name, True)
                        if pd:
                            property_dicts.append(pd)

        for sd in sketch_dicts:
            sd["type"] = "Source"
            sd["type_filter_key"] = "type:Source"
            source_dicts.append(sd)

        for sd in spreadsheet_dicts:
            sd["type"] = "Source"
            sd["type_filter_key"] = "type:Source"
            source_dicts.append(sd)

        for pd in property_dicts:
            pd["type"] = "Source"
            pd["type_filter_key"] = "type:Source"
            source_dicts.append(pd)

        return source_dicts

    def updateReferences(self):
        """returns a list of reference dictionaries"""
        property_refs = self.getPropertyReferences()
        sheet_refs = self.getSpreadsheetReferences()
        sketch_refs = self.getSketchReferences()
        source_refs = self.getSourceReferences()

        self.references = property_refs + sheet_refs + sketch_refs
        special_dicts = self.getSpecialReferences()

        #hidden refs duplicates should be removed from references
        duplicates = []
        for ref in self.references:
            for sd in special_dicts:
                if sd["type"] not in ["Hidden",]:
                    continue
                if bool(sd["document"].Name == ref["document"].Name
                        and sd["name"] == ref["name"]
                        and ref["object"].Name == sd["object"].Name):
                    duplicates.append(ref)
        for duplicate in duplicates:
            if duplicate in self.references:
                self.references.remove(duplicate)
        self.references += special_dicts

        #source refs should be pruned of duplicates already in references
        duplicates = []
        for sf in source_refs:
            for ref in self.references:
                if bool(sf["document"].Name == ref["document"].Name
                        and sf["name"] == ref["name"]
                        and ref["object"].Name == sf["object"].Name):
                    duplicates.append(sf)
        for duplicate in duplicates:
            if duplicate in source_refs:
                source_refs.remove(duplicate)

        self.references += source_refs


    def applyFilters(self):
        """Rebuild the table using the current filter selections."""
        self.table.setSortingEnabled(False) #just in case it tries to sort while adding rows
        self.model.removeRows(0, self.model.rowCount())

        for ref_dict in self.references:
            if self.isFiltered(ref_dict):
                self.addRow(ref_dict)

        self.table.setSortingEnabled(True)
        #sometimest the value and expression fields can be excessively long, so don't resize it contents
        self.table.horizontalHeader().resizeSections(QtWidgets.QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(self.VALUE_COLUMN, QtWidgets.QHeaderView.Interactive)
        self.table.setColumnWidth(self.VALUE_COLUMN, 180)
        self.table.horizontalHeader().setSectionResizeMode(self.EXPRESSION_COLUMN, QtWidgets.QHeaderView.Interactive)
        self.table.setColumnWidth(self.EXPRESSION_COLUMN, 180)


    def doCommandTransaction(self, obj, name, txt, cmd, transaction=None):
        obj.Document.openTransaction(transaction if transaction else f"update {obj.Label}.{name} to {txt}")
        try:
            FreeCADGui.doCommand(cmd)
            obj.Document.commitTransaction()
            obj.Document.recompute()
            return True
        except Exception as exc:
            obj.Document.abortTransaction()
            FreeCAD.Console.PrintCritical(f"DD: exception updating {obj.Label}.{name} to {txt} -> {exc}")
            return False

    def validateUnitMatch(self, obj, name, txt, isExpression):
        """ensure units match before allowing setting of references, also handle special property types
           txt is the user value.  Returning False means it is a mismatch and we handled it here """
        def stringFromPlacement(plm):
            x,y,z = plm.Base
            y,p,r = plm.Rotation.getYawPitchRoll()
            return f"App.Placement(App.Vector({x},{y},{z}), App.Rotation({y},{p},{r}))"

        def qFromString(obj, txt):
            values = obj.evalExpression(txt) #a tuple with 4 elements
            values = tuple(float(v) for v in values)
            value_string = "tuple(" if isExpression else " ("
            for val in values:
                value_string += f" {val}"
                value_string += ";" if isExpression else ","
            if values:
                value_string = value_string[:-1] + " )"
            else:
                value_string = value_string + " )"
            return value_string

        def objToCmd(link, obj):
            return f"FreeCAD.getDocument({obj.Document.Name!r}).getObject({link.Name!r})"

        def linkStringFromLink(link):
            """link could be a document object, or a list of objects or tuple
               or list of tuples"""
            if isinstance(link, FreeCAD.DocumentObject):
                return objToCmd(link, link)
            elif isinstance(link, list):
                link_string = "["
                for list_item in link:
                    if isinstance(list_item, FreeCAD.DocumentObject):#LinkList type
                        link_string += objToCmd(list_item, list_item) + ","
                    elif isinstance(list_item, tuple): #LinkSubList related type
                        o,sublist = list_item
                        link_string += f"({objToCmd(o, o)}, {sublist}),"

                link_string = link_string[:-1] + "]"
                return link_string

        ptype = None
        if hasattr(obj,name):
            ptype = obj.getTypeIdOfProperty(name)

        if obj.isDerivedFrom("Spreadsheet::Sheet"): #sheets have dynamic unit types
            return True

        if ".Q" in name:
            if not isExpression:
                txt = txt if txt else "tuple(0.0 ; 0.0 ; 0.0 ; 1.0)" #identity rotation
                value_string = qFromString(obj, txt)
                cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}.{name} = {value_string}\n"
            else:
                if txt:
                    value_string = qFromString(obj, txt)
                    cmd = f"App.getDocument('{obj.Document.Name}').{obj.Name}.setExpression({name!r},{txt!r})\n"
                else:
                    cmd = f"App.getDocument('{obj.Document.Name}').{obj.Name}.setExpression({name!r}, None)\n"
            self.doCommandTransaction(obj, name, txt, cmd)
            return False
        if ptype == "App::PropertyQuantity":
            #Quantity properties can change unit types, which must be done before assigning the value
            #but if the user enters a unitless value we should not change the unit type to unitless
            new_unit = App.Units.Unit(txt).Type
            new_unit = new_unit if new_unit != "1" else "Unitless"
            existing_unit = App.Units.Unit(obj.evalExpression(name)).Type
            existing_unit = existing_unit if existing_unit != "1" else "Unitless"
            if new_unit != "Unitless" and new_unit != existing_unit:
                FreeCAD.Console.PrintUserWarning(f"DD: Warning {obj.Label}.{name} is changing "
                            f"from {existing_unit} to {new_unit}.  Use UNDO if this is an accident.\n")
                cmd = f"App.getDocument('{obj.Document.Name}').{obj.Name}.{name} = App.Units.Unit('{txt}')\n"
                transaction = f"Change {obj.Label}.{name} unit type from {existing_unit} to {new_unit}"
                self.doCommandTransaction(obj, name, txt, cmd, transaction)
                if not hasattr(obj, "DynamicData"):
                    FreeCAD.Console.PrintUserWarning(f"{obj.Label}.{name} unit type has been changed, but Quantity property "
                    "types are best placed in DynamicData dd objects or else unit changes will not be persistent "
                    "across FreeCAD sessions.  (Requires dd object has Container class installed.)")
            return True #True means continue processing this property, else False would mean it is all done
        elif ptype == "App::PropertyString":
            self.doCommandTransaction(obj, name, txt, f"App.getDocument('{obj.Document.Name}').{obj.Name}.{name} = '{txt}'\n")
            return False
        elif ptype == "App::PropertyInteger":
            if not isExpression:
                txt = txt if txt else '0'
                value = obj.evalExpression(str(txt))
                if value != int(value):
                    FreeCAD.Console.PrintUserWarning(f"DD Warning: {txt} does not resolve to an integer type, "
                        "some accuracy may be lost. value  = {value} int(value) = {int(value)}\n")
                cmd = f"App.getDocument('{obj.Document.Name}').{obj.Name}.{name} = {int(value)}\n"
            else:
                txt = txt if txt else None
                cmd = f"App.getDocument('{obj.Document.Name}').{obj.Name}.setExpression({name!r},{txt!r})\n"
            self.doCommandTransaction(obj, name, txt, cmd)
            return False
        elif ptype == "App::PropertyBool":
            if isExpression:
                txt = f"'{txt}'" if txt else None
                cmd = f"App.getDocument('{obj.Document.Name}').{obj.Name}.setExpression('{name}',{txt})\n"
            else:
                txt = txt if txt else "0" #evaluates to false if txt is an empty string
                cmd = f"App.getDocument('{obj.Document.Name}').{obj.Name}.{name} = {bool(obj.evalExpression(txt))}\n"
            self.doCommandTransaction(obj, name, txt, cmd)
            return False
        elif ptype in ["App::PropertyVector","App::PropertyPosition", "App::PropertyDirection", "App::PropertyVectorDistance"]:
            if not isExpression:
                if not txt:
                    evaluated = "create(<<vector>>)"
                else:
                    evaluated = obj.evalExpression(txt)
                cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}.{name} = App.{evaluated}\n"
            else:
                if not txt:
                    cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}.setExpression({name!r},None)\n"
                else:
                    cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}.setExpression({name!r},{txt!r})\n"
            self.doCommandTransaction(obj, name, txt, cmd)
            return False
        elif ptype == "App::PropertyMatrix":
            if not isExpression:
                txt = txt if txt else "create(<<matrix>>)"
                evaluated = obj.evalExpression(txt)
                mstring = "App.Matrix(" + str(evaluated).replace("Matrix","").replace("(","").replace(")","")+")"
                cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}.{name} = {mstring}\n"
            else:
                if txt:
                    cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}.setExpression({name!r},{txt!r})\n"
                else:
                    cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}.setExpression({name!r}, None)\n"
            self.doCommandTransaction(obj, name, txt, cmd)
            return False
        elif ptype == "App::PropertyRotation":
            if not isExpression:
                txt = txt if txt else "create(<<rotation>>)"
                evaluated = obj.evalExpression(txt)
                cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}.{name} = App.{evaluated}\n"
            else:
                if txt:
                    cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}.setExpression({name!r},{txt!r})\n"
                else:
                    cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}.setExpression({name!r}, None\n"
            self.doCommandTransaction(obj, name, txt, cmd)
            return False
        elif ptype == "App::PropertyPlacement":
            expr = txt if txt else None
            txt = txt if txt else "create(<<placement>>)"
            plm = obj.evalExpression(txt)
            plm_string = stringFromPlacement(plm)

            if not isExpression:
                cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}.{name} = {plm_string}\n"
            else:
                txt = txt if txt else None
                cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}.setExpression({name!r},{expr!r})\n"
            self.doCommandTransaction(obj, name, txt, cmd)
            return False
        elif ptype == "App::PropertyPlacementList":
            if not isExpression:
                txt = txt if txt else "list(create(<<placement>>))"
                placements = obj.evalExpression(txt)
                placements_string = "["
                for plm in placements:
                    placements_string += stringFromPlacement(plm) + ";"
                if placements: #should always be at least one, so remove last semicolon
                    placements_string = placements_string[:-1] + "]"
                else:
                    placements_string = placements_string + "]"
                cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}.{name} = {placements_string}\n"
            else:
                txt = txt if txt else None
                if not txt is None:
                    cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}.setExpression({name!r},{txt!r})\n"
                else:
                    cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}.setExpression({name!r}, None)\n"
            self.doCommandTransaction(obj, name, txt, cmd)
            return False
        elif ptype == "App::PropertyVectorList":
            if not isExpression:
                txt = txt if txt else "list(create(<<vector>>))"
                vectors = obj.evalExpression(txt)
                vectors = str(vectors)
                cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}.{name} = {vectors.replace('Vector','App.Vector')}\n"
            else:
                txt = txt if txt else None
                if not txt is None:
                    cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}.setExpression({name!r},{txt!r})\n"
                else:
                    cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}.setExpression({name!r}, None)\n"
            self.doCommandTransaction(obj, name, txt, cmd)
            return False
        elif ptype in ["App::PropertyIntegerList","App::PropertyFloatList", "App::PropertyStringList"]:
            if not isExpression:
                value = obj.evalExpression(txt) if txt else []
                converted = value if not "Integer" in ptype else [int(v) for v in value]
                cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}.{name} = {converted}\n"
            else:
                txt = f"{txt!r}" if txt else None
                cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}.setExpression({name!r}, {txt})\n"
            self.doCommandTransaction(obj, name, txt, cmd)
            return False
        elif ptype and "Link" in ptype:
            val = self.cmd.processLinkTypes(ptype.replace("App::Property",""), obj.Document, txt)

            if isExpression:
                f"App.getDocument({obj.Document.Name!r}).{obj.Name}.setExpression({name!r},{txt})\n"
            else:
                val_string = linkStringFromLink(val)
                cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}.{name} = {val_string}\n"
            self.doCommandTransaction(obj, name, txt, cmd)
            return False
        if txt:
            if obj.isDerivedFrom("Sketcher::SketchObject"):
                name = f"Constraints.{name}" if not name.startswith("Constraints[") else name
            evaluated = obj.evalExpression(name)
            try:
                value_type = App.Units.Unit(f"{evaluated!r}").Type #existing type
            except ValueError as exc:
                FreeCAD.Console.PrintCritical(f"DD unable to determine unit type of {txt} -> {exc}\n")
                return False
            try:
                text_type = App.Units.Unit(str(obj.evalExpression(txt))).Type #type the user wants to apply
            except Exception as exc:
                FreeCAD.Console.PrintCritical(f"DD: obj.evalExpression() cannot parse {txt} in validateUnitMatch() -> {exc}\n")
                obj.Document.recompute()
                return False
            if value_type != text_type and text_type != '1': #'1' means unitless float
                FreeCAD.Console.PrintCritical(f"DD: cannot set {obj.Label}.{name} to {txt} unit mismatch error ({text_type} to {value_type})\n")
                obj.Document.recompute()
                return False

        return True #units match or unitless value is being applied or txt is ""

    def hasConflictingExpressions(self, obj, name):

        def conflict_path(path):
            parts = path.lstrip(".").split(".") #"Placement.Base.x" => ["Placement","Base","x"]
            for i, part in enumerate(parts):
                if part in ("Q", "Angle", "Axis"):
                    return ".".join(parts[:i]) #e.g.
            return ".".join(parts) #e.g. Placement.Base.y

        target = conflict_path(name)

        for path, expression in obj.ExpressionEngine:
            if path.lstrip(".") == name.lstrip("."):
                continue
            bound = conflict_path(path)
            if bool(target == bound or target.startswith(bound + ".")
                        or bound.startswith(target + ".")):
                FreeCAD.Console.PrintUserWarning(f"DD: {obj.Document.Name}#{obj.Label}.{name} "
                                        f"has expression conflict with {path} -> {expression}\n")
                return target, path, expression
        return False

    def onItemDoubleClicked(self, index):
        def valueChanged(val):
            try:
                evaluated = obj.evalExpression(str(val))
                evaluated_label.setStyleSheet("color: black;")
                evaluated_label.setText(str(evaluated))
                conversion_label.setText(self.getValueAs(evaluated))
                return
            except Exception as exc:
                evaluated_label.setStyleSheet("color: red;")
                evaluated_label.setText(str(exc))
            #might be a Link type property, so that status requires special handling
            #if it is, the above status will get overwritten below
            if not hasattr(obj, prop):
                return
            ptype = obj.getTypeIdOfProperty(prop).replace("App::Property", "")
            if "Link" not in ptype:
                return
            try:
                evaluated = self.cmd.processLinkTypes(ptype, obj.Document, val)
                new_dict = ref_dict.copy()
                new_dict["value"] = evaluated
                evaluated_string = self.formatValue(new_dict)
                evaluated_label.setStyleSheet("color: black;")
                evaluated_label.setText(evaluated_string if evaluated_string else "None")
            except Exception as exc:
                evaluated_label.setStyleSheet("color: red;")
                evaluated_label.setText(str(exc))

        if index.column() != self.VALUE_COLUMN and \
                index.column() != self.EXPRESSION_COLUMN:
            return

        item = self.model.itemFromIndex(index)
        if not item or not item.isEditable():
            return

        name_item = self.model.item(index.row(), 0)
        ref_dict = name_item.data(QtCore.Qt.UserRole) if name_item else None
        if not ref_dict:
            return

        prop = ref_dict["name"]
        value = ref_dict["value"]
        obj = ref_dict["object"]
        # if not hasattr(value, "Unit") and not isinstance(value, float) and \
        #             not isinstance(value, int) and not isinstance(value, str):
        #     return

        dlg = QtWidgets.QDialog(self.table)
        dlg.setWindowTitle(f"Edit {prop}")
        layout = QtWidgets.QFormLayout(dlg)

        INT_MIN = -(2**31)
        INT_MAX = (2**31) - 1

        if index.column() == self.EXPRESSION_COLUMN:
            widget = FreeCADGui.UiLoader().createWidget("Gui::ExpLineEdit")

        elif isinstance(value, int):
            widget = FreeCADGui.UiLoader().createWidget("Gui::IntSpinBox")
            widget.setRange(INT_MIN, INT_MAX)

        elif isinstance(value, float):
            widget = FreeCADGui.UiLoader().createWidget("Gui::DoubleSpinBox")
            widget.setRange(-1e100, 1e100)
            widget.setDecimals(8)
        elif isinstance(value, FreeCAD.Units.Quantity):
            widget = FreeCADGui.UiLoader().createWidget("Gui::QuantitySpinBox")
        else:
            widget = FreeCADGui.UiLoader().createWidget("Gui::ExpLineEdit")

        widget.setParent(dlg)
        if hasattr(widget, "valueChanged"):
            widget.valueChanged.connect(valueChanged)
            widget.lineEdit().textChanged.connect(valueChanged)
        else:
            widget.textChanged.connect(valueChanged)
        layout.addRow(prop, widget)

        evaluated_label = QtWidgets.QLabel()
        layout.addRow(evaluated_label)

        conversion_label = QtWidgets.QLabel(self.getValueAs(value))
        layout.addRow(conversion_label)

        if hasattr(widget, "lineEdit"):
            widget.lineEdit().setText(item.text())
        else:
            widget.setText(item.text())

        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok |
            QtWidgets.QDialogButtonBox.StandardButton.Cancel,
            parent=dlg
        )
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        layout.addRow(buttons)

        widget.setFocus()
        widget.selectAll()

        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            item.setText(widget.text())

    def onItemChanged(self, item):
        first_item = self.model.item(item.row(), 0)
        ref_dict = first_item.data(QtCore.Qt.UserRole)
        column = item.column()
        obj = ref_dict["object"]
        name = ref_dict["name"] #property/alias/constraint name
        txt = item.text()

        if column == self.VALUE_COLUMN:
            if not self.validateUnitMatch(obj, name, txt, isExpression=False):
                obj.Document.recompute()
                self.hasConflictingExpressions(obj, name)
                return
            #if expression column has a value or if this is a spreadsheet,
            #then the value column will be readonly, so we do not reach here
            if obj.isDerivedFrom("Sketcher::SketchObject"):
                cons = obj.Constraints
                for ii,con in enumerate(cons):
                    if con.Name == name or name == f"Constraints[{ii}]":
                        try:
                            cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}" + \
                                  f".setDatum({ii}, App.getDocument({obj.Document.Name!r})." + \
                                  f"{obj.Name}.evalExpression({txt!r}))"
                            self.doCommandTransaction(obj, name, txt, cmd)
                            # obj.Document.openTransaction(f"set {obj.Label}.{name} to {txt}")
                            # obj.setDatum(ii, FreeCAD.Units.Quantity(obj.evalExpression(txt)))
                            # obj.Document.commitTransaction()
                            break
                        except Exception as exc:
                            obj.Document.abortTransaction()
                            FreeCAD.Console.PrintCritical(f"DD exception setting {obj.Label}.{name} to {txt} -> {exc}")

            else: #all are dynamic properties because Spreadsheets are only set by expression
                txt = txt if txt != "" else '0'
                try:
                    quantity = App.Units.Quantity(obj.evalExpression(txt))
                    if ".Angle" in name:
                        quantity = math.radians(quantity)

                    cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}.{name} = {quantity.Value if hasattr(quantity,'Value') else quantity}\n"
                    if not self.doCommandTransaction(obj, name, txt, cmd):
                        cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}.setExpression({name!r},{obj.evalExpression({txt})!r}\n"
                        cmd += f"App.getDocument({obj.Document.Name!r}).{obj.Name}.recompute()\n"
                        cmd += f"App.getDocument({obj.Document.Name!r}).{obj.Name}.setExpression({name!r},None)\n"
                        self.doCommandTransaction(obj, name, txt, cmd)
                except Exception as exc:
                    FreeCAD.Console.PrintMessage(f"DD INFO: Unable to evaluate {txt!r} in onItemChanged() -> {exc}\n")



        elif column == self.EXPRESSION_COLUMN:
            if not self.validateUnitMatch(obj, name, txt, isExpression=True):
                obj.Document.recompute()
                self.hasConflictingExpressions(obj, name)
                return
            if obj.isDerivedFrom("Spreadsheet::Sheet"):
                cell = obj.getCellFromAlias(name) #cell is a string, e.g. "B1"
                try:
                    txt = f"={txt}" if txt else "0"
                    obj.Document.openTransaction(f"update alias {obj.Label}.{name} to {txt}")
                    obj.set(cell, txt)
                    obj.Document.commitTransaction
                except Exception as exc:
                    obj.Document.abortTransaction()
                    FreeCAD.Console.PrintCritical(f"DD: exception setting alias {obj.Label}.{name} to {txt} -> {exc}")

            elif obj.isDerivedFrom("Sketcher::SketchObject"):
                conPath = f"Constraints.{name}" if not name.startswith("Constraints[") else name
                if txt:
                    cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}.setExpression({conPath!r},{txt!r})"
                else:
                    cmd = f"App.getDocument({obj.Document.Name!r}).{obj.Name}.setExpression({conPath!r}, None)"
                self.doCommandTransaction(obj, name, txt, cmd)


            else:
                if txt:
                    cmd = f"App.getDocument('{obj.Document.Name}').{obj.Name}.setExpression('{name}', '{txt}')\n"
                else:
                    cmd = f"App.getDocument('{obj.Document.Name}').{obj.Name}.setExpression('{name}', None)\n"
                self.doCommandTransaction(obj, name, txt, cmd)
        obj.Document.recompute()
        self.hasConflictingExpressions(obj, name)

    def formatValue(self, ref_dict):
        """this formats the value field into a form ready for the expression engine
           parser.  This way we can pass it in directly to evalExpression().  the
           output is what the user will see in the value field """
        def formatPlacement(plm):
            yaw, pitch, roll = plm.Rotation.getYawPitchRoll()
            ret = f"create(<<placement>> ; "
            ret += f" create(<<vector>>; {plm.Base.x} ; {plm.Base.y} ; {plm.Base.z} ) ; "
            ret += f"create(<<rotation>> ; {yaw} ; {pitch} ; {roll} ))"
            return ret
        def formatLinkType(link, allowCrossLinking):
            if isinstance(link, FreeCAD.DocumentObject):
                return f"{link.Document.Name}#{link.Label}" \
                        if allowCrossLinking else f"{link.Label}"
            elif isinstance(link, list):
                link_string = "["
                for list_item in link:
                    if isinstance(list_item, FreeCAD.DocumentObject):
                        link_string += f"{list_item.Document.Name}#" \
                                        if allowCrossLinking else ""
                        link_string += list_item.Label + ", "
                    elif isinstance(list_item, tuple):
                        link_string += "("
                        o,sublist = list_item
                        link_string += f"{o.Document.Name}#" if allowCrossLinking else ""
                        link_string += o.Label + ", ("
                        for sub in sublist:
                            link_string += sub + ","
                        link_string = link_string[:-1] + ")), "
                link_string = link_string[:-2] + "]"
                return link_string
            else:
                return link

        reftype = ref_dict["type"]
        obj = ref_dict["object"]
        name = ref_dict["name"]

        if bool(reftype == "Component" or reftype == "Special" or reftype == "Hidden") and ".Q" in name:
            values = ref_dict["value"]
            ret = "tuple("
            for value in values:
                ret += f" {value} ;"
            ret = ret[:-1] + ")" if values else ret + ")"
            return ret

        if reftype in ["Alias","Constraint","Component"]:
            return ref_dict["value"]

        ptype = obj.getTypeIdOfProperty(name) if hasattr(obj, name) else None
        if ptype in ["App::PropertyFloatList","App::PropertyIntegerList"]:
            values = ref_dict["value"]
            ret = "list("
            for value in values:
                ret += f"{value};"
            ret = ret[:-1] + ")" if values else ret + ")"
            return ret
        elif ptype == "App::PropertyStringList":
            values = ref_dict["value"]
            ret = "list("
            for value in values:
                ret += f"<<{value}>>;"
            ret = ret[:-1] + ")" if values else ret + "<<>>;)"
            return ret
        elif ptype in ["App::PropertyVector","App::PropertyVectorDistance","App::PropertyPosition","App::PropertyDirection"]:
            x,y,z = obj.evalExpression(name)
            return f"create(<<vector>>;{x};{y};{z})"
        elif ptype == "App::PropertyPlacement":
            plm = obj.evalExpression(name)
            return formatPlacement(plm)
        elif ptype == "App::PropertyPlacementList":
            plm_list = obj.evalExpression(name)
            ret = "list("
            for plm in plm_list:
                ret += f"{formatPlacement(plm)} ; "
            ret = ret[:-2] + ")"
            return ret
        elif ptype == "App::PropertyVectorList":
            vectors = obj.evalExpression(name)
            vector_strings = [f"create(<<vector>>;{v.x};{v.y};{v.z})" for v in vectors]
            ret = "list("
            for vs in vector_strings:
                ret += vs + ","
            ret = ret[:-1] + ")"
            return ret
        elif ptype == "App::PropertyRotation":
            rot = obj.evalExpression(name)
            yaw,pitch,roll = rot.getYawPitchRoll()
            return f"create(<<rotation>>;{yaw};{pitch};{roll})"
        elif ptype == "App::PropertyMatrix":
            mat = obj.evalExpression(name)
            values = [m for m in mat.A]
            ret = f"create(<<matrix>> ; "
            for v in values:
                ret += " " + str(v) + " ;"
            if values:
                ret = ret[:-1] + " )"
            else:
                ret = ret + " )"
            return ret
        elif ptype and "Link" in ptype:
            return formatLinkType(ref_dict["value"], "X" in ptype)
        return ref_dict["value"]

    def addRow(self, ref_dict):
        """Add one reference to the table as a row of cells.
        property name, type, object label, document name, value (as a string), expression (if any)
        value is editable as a string unless expression is set.  Expression field is always editable.
        All other fields are readonly.  Tooltip will show dependency information for this particular
        reference.
        """
        object = ref_dict["object"]
        document = ref_dict["document"]
        name = ref_dict["name"]
        expression = ref_dict["expression"]
        value = ref_dict["value"]
        isDriving = True #for sketch constraints

        row_values = [
            name,
            self.formatValue(ref_dict),
            expression,
            object.Label,
            document.Name,
            ref_dict["type"],
        ]

        items = [QtGui.QStandardItem("" if value is None else str(value))
                  for value in row_values]
        ptype = ""
        conversion_tip = ""
        tip = f"Document: {document.Name}\n"
        tip += f"Object: {object.Label}\n"
        tip += f"Value: {ref_dict['value']}\n"
        tip += f"Expression: {expression}\n"
        tip += f"Type: {ref_dict['type']}\n"
        if hasattr(object, name):
            ptype = f"[{object.getTypeIdOfProperty(name)}]"
            tip += ptype + "\n"
        elif object.isDerivedFrom("Sketcher::SketchObject"):
            for ii,con in enumerate(object.Constraints):
                if con.Name == name or name == f"Constraints[{ii}]":
                    ptype = f"[Constraint::{con.Type}]"
                    isDriving = con.Driving
                    ptype += " (non driving)" if not isDriving else " (driving)"
                    break
            tip += ptype + "\n"
        if hasattr(value, "Unit"):
            conversion_tip += self.getValueAs(value)
        dependencies_tip = self.dependenciesToTipString(ref_dict)


        #items go into the columns for this row
        for ii,item in enumerate(items):

            #only allow value to be edited if expression field is empty
            #spreadsheets never allow value to be edited, must use expression field
            #expression field always editable unless it is a non-driving constraint
            editable = False
            if ii == self.VALUE_COLUMN:
                if not expression and not object.isDerivedFrom("Spreadsheet::Sheet"):
                    editable = True
            elif ii == self.EXPRESSION_COLUMN:
                editable = True
            if object.isDerivedFrom("Sketcher::SketchObject"):
                if ii == self.VALUE_COLUMN:
                    editable = isDriving and not expression
                elif ii == self.EXPRESSION_COLUMN:
                    editable = isDriving

            item.setEditable(editable)
            if ii == self.VALUE_COLUMN or ii == self.EXPRESSION_COLUMN:
                item.setToolTip(tip + conversion_tip)
            elif ii == self.NAME_COLUMN:
                item.setToolTip(tip + dependencies_tip)
            else:
                item.setToolTip(tip + conversion_tip + dependencies_tip)
            if "non driving" in ptype:
                item.setBackground(QtGui.QColor("lightblue"))

            if ref_dict["type"] == "Hidden":
                item.setBackground(QtGui.QColor("lightyellow"))


        items[0].setData(ref_dict, QtCore.Qt.UserRole)

        self.model.appendRow(items)

    def dependenciesToTipString(self, ref_dict):
        dependencies_tip = f"Dependencies: \n" if ref_dict["dependencies"] else "No dependencies"
        for dep in ref_dict["dependencies"]:
            dep_obj = dep[0]
            for prop,expr in dep[1]:
                dependencies_tip += f"  {dep_obj.Label}.{prop} = {expr} -> {dep_obj.evalExpression(expr)}\n"
        return dependencies_tip

    def isFiltered(self, ref_dict):
        """Return true if the checkbox(es) are checked for this reference, which
        means add it to the table"""

        #names ending in underscore are not shown, e.g. Length_
        if not ref_dict or ref_dict["name"].endswith("_"):
            return False

        #Type, can be Property(from app::featurepython or app::varset)
        #or can be Constraint, Alias, Special (added manually by user),
        #or Component, which means it is a Property type but with subtypes
        #examples of Component: Vector.x, Placement.Base.z

        type_selected = any(
            checkbox.property("filter_key")
            == ref_dict["type_filter_key"]
            and checkbox.isChecked()
            for checkbox in self.typeGroup.group.checkboxes
        )

        if not type_selected:
            return False

        #special references bypass all other filters.
        #this allows to filter out an object, but still view certain properties
        if ref_dict["type"] in ["Special", "Hidden", "Source"]:
            return True

        #document
        document_selected = any(
            checkbox.property("filter_key") == ref_dict["document_filter_key"]
            and checkbox.isChecked()
            for checkbox in self.documentGroup.group.checkboxes
        )

        if not document_selected:
            return False

        #Object
        object_selected = any(
            checkbox.property("filter_key")
            == ref_dict["object_filter_key"]
            and checkbox.isChecked()
            for checkbox in self.objectGroup.group.checkboxes
        )

        if not object_selected:
            return False
        return True


class ReferencesDockWidget(QtWidgets.QDockWidget):
    def __init__(self, parent=None, cmd=None):
        super().__init__(parent)
        self.cmd = cmd
        self.last_recompute = None
        self.filter_state = {"type:Hidden"} #hide those Hidden types by default
        self.refWidget = ReferencesWidget(self, self.filter_state, cmd=self.cmd)
        self.setWidget(self.refWidget)
        mw = FreeCADGui.getMainWindow()
        self.setObjectName("DynamicDataReferencesDock")
        mw.addDockWidget(QtCore.Qt.LeftDockWidgetArea, self)
        self.restoreDockState()
        self.topLevelChanged.connect(self.onDockStateChanged)
        self.dockLocationChanged.connect(self.onDockLocationChanged)
        self.setWindowTitle("DynamicData References")
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose, True)
        FreeCAD.addDocumentObserver(self)
        self.rebuildTimer = QtCore.QTimer(self)
        self.rebuildTimer.setSingleShot(True)
        self.rebuildTimer.setInterval(1000)
        self.rebuildTimer.timeout.connect(self.rebuild)

    def onDockStateChanged(self, floating):
        QtCore.QTimer.singleShot(0, self.saveDockState)

    def onDockLocationChanged(self, area):
        QtCore.QTimer.singleShot(0, self.saveDockState)

    def tabHelper(self, mw):
        """if the dock widget is tabbed in a QTabBar, then find the index and
           remember it"""
        for bar in mw.findChildren(QtWidgets.QTabBar):
            for i in range(bar.count()):
                if bar.tabText(i) == self.windowTitle():
                    return bar, i
        return None, -1

    def saveDockState(self):
        """remember docking position"""
        pg = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/DynamicData")
        mw = FreeCADGui.getMainWindow()
        state = mw.saveState(1)
        state_string = bytes(state.toBase64()).decode("ascii")
        pg.SetString("ReferencesDockState", state_string)
        bar,idx = self.tabHelper(mw)
        pg.SetInt("DockTabPosition", idx)

    def restoreDockState(self):
        """try to restore previously docked position, else make it a floating window"""
        pg = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/DynamicData")
        remember = pg.GetBool("RememberDockPosition",True)
        tab_idx = pg.GetInt("DockTabPosition", -1)
        state_string = pg.GetString("ReferencesDockState", "")
        if remember and state_string:
            state = QtCore.QByteArray.fromBase64(state_string.encode("ascii"))
            mw = FreeCADGui.getMainWindow()
            mw.restoreState(state, 1)
            bar,idx = self.tabHelper(mw)
            if bar and tab_idx != idx:
                bar.moveTab(idx, tab_idx)
        else:
            self.setFloating(True)

    def scheduleRebuild(self):
        self.rebuildTimer.start()

    def rebuild(self):
        # Rebuild the references table and filters
        self.refWidget.rebuild()

    def closeEvent(self, event):
        self.saveDockState()
        FreeCAD.removeDocumentObserver(self)
        super().closeEvent(event)

    def slotUndoDocument(self, doc):
        self.refreshDocument(doc, None, None)

    def slotUndo(self):
        self.refreshDocument(None, None, None)

    def slotRedo(self):
        self.refreshDocument(None, None, None)

    def slotRedoDocument(self, doc):
        self.refreshDocument(doc, None, None)

    def slotRelabelDocument(self, doc):
        self.refreshDocument(doc, None, None)

    def slotActivateDocument(self, doc):
        self.refreshDocument(doc, None, None)

    def slotRecomputedDocument(self, doc):
        self.refreshDocument(doc, None, None)

    def slotChangedDocument(self, doc, prop):
        self.refreshDocument(doc, None, prop)

    def slotCreatedDocument(self, doc):
        self.refreshDocument(doc, None, None)

    def slotDeletedDocument(self, doc):
        self.refreshDocument(doc, None, None)

    def slotChangedObject(self, obj, prop):
        if obj.__class__.__module__ == "Gui":
            return
        self.refreshDocument(obj.Document, obj, prop)

    def slotCreatedObject(self, obj):
        self.refreshDocument(obj.Document, obj, None)

    def slotDeletedObject(self, obj):
        self.refreshDocument(obj.Document, obj, None)

    def slotRecomputedObject(self, obj):
        self.refreshDocument(obj.Document, obj, None)

    def slotAppendDynamicProperty(self, obj, prop):
        self.refreshDocument(obj.Document, obj, prop)

    def slotRemoveDynamicProperty(self, obj, prop):
        self.refreshDocument(obj.Document, obj, prop)

    def refreshDocument(self, doc, obj, prop):
        # FreeCAD.Console.PrintMessage(
        #     f"DD: refreshDocument() -> doc = {doc}, obj = {obj}, prop = {prop}\n"
        # )
        self.scheduleRebuild()


class DynamicDataReferencesCommandClass(DynamicDataBaseCommandClass):
    """Get the references in the open documents"""

    def GetResources(self):
        return {'Pixmap'  : os.path.join( iconPath , 'DynamicDataLogo.svg'),
                'MenuText': "Get &References",
                'Accel'   : "Ctrl+Shift+D,R",
                'ToolTip' : "Get the references in open documents"}

    def __init__(self):
        self.dock = None

    def Activated(self):
        if self.dock is None:
            self.dock = ReferencesDockWidget(FreeCADGui.getMainWindow(), cmd=self)
            self.dock.destroyed.connect(
                lambda: setattr(self, "dock", None)
            )
        self.dock.show()
        self.dock.raise_()
        self.dock.activateWindow()

        return

    def IsActive(self):
        if not FreeCAD.ActiveDocument:
            return False
        return True

#Gui.addCommand("DynamicDataReferences", DynamicDataReferencesCommandClass())
####################################################################################
# toggle container class installation status

class DynamicDataToggleContainerClassCommandClass(DynamicDataBaseCommandClass):
    """Toggle Container Proxy Class Install or Remove"""

    def GetResources(self):
        return {'Pixmap'  : os.path.join( iconPath , 'ToggleContainerClass.svg'),
                'MenuText': "Toggle Container C&lass",
                'Accel'   : "Ctrl+Shift+D,L",
                'ToolTip' : "Install or uninstall the Container proxy class"}

    def __init__(self):
        self.obj = None #will be the dd object

    def IsInstalled(self):
        """returns True if the proxy is already installed"""
        if hasattr(self.obj, "Proxy") \
            and self.obj.Proxy is not None:
            return True
        else:
            return False

    def Activated(self):
        doc = FreeCAD.ActiveDocument
        if not self.IsInstalled():
            transaction_msg = f"Install Container Proxy to {self.obj.Label}"
            msg = f"Container Proxy installed to {self.obj.Label}"
        else:
            transaction_msg = f"Remove Container Proxy from {self.obj.Label}"
            msg = f"Container Proxy removed from {self.obj.Label}"

        doc.openTransaction(transaction_msg)
        self.toggleContainerClass(self.obj, not self.IsInstalled())
        doc.commitTransaction()
        FreeCAD.Console.PrintNotification(msg)
        doc.recompute()
        return

    def IsActive(self):
        if not FreeCAD.ActiveDocument:
            return False
        selection = Gui.Selection.getSelection()
        if len(selection) == 1:
            self.obj = selection[0]
            return True
        #in case nothing is selected we can use the dd object, but only if there is only 1 dd object
        objs = [obj for obj in FreeCAD.ActiveDocument.Objects if hasattr(obj, "DynamicData")]
        if len(objs) == 1:
            self.obj = objs[0]
            return True
        return False



    def getHelp(self):
        return ["Created with DynamicData (v"+__version__+") workbench.",
                "This is a simple container object built",
                "for holding custom properties."
]

#Gui.addCommand("DynamicDataToggleContainerClass", DynamicDataToggleContainerClassCommandClass())

####################################################################################
# Create or edit an existing configuration

class DynamicDataCreateConfigurationCommandClass(DynamicDataBaseCommandClass):
    """Create or edit a configuration command"""
    class DynamicDataConfigurationDlg(QtGui.QDialog):
        def __init__(self,dd):
            super(DynamicDataCreateConfigurationCommandClass.DynamicDataConfigurationDlg, self).__init__(Gui.getMainWindow())
            self.setAttribute(QtCore.Qt.WA_WindowPropagation, True)
            self.setAttribute(QtCore.Qt.WA_DeleteOnClose, True)
            self.setWindowTitle(f"DynamicData v{__version__} Configuration Editor")
            self.setWindowIcon(QtGui.QIcon("Resources/icons/DynamicDataCreateConfiguration.svg"))
            self.dd = dd
            self.configuration = {}
            self.curLineEdit = None #used only in event filter and handleCtrlTab()
            hasConfig = self.getConfigurationFromObject()
            lay = QtGui.QVBoxLayout(self)
            self.setLayout(lay)
            self.nameRow = QtGui.QHBoxLayout()
            lay.addLayout(self.nameRow)
            self.configurationNameLabel = QtGui.QLabel("Configuration name:")
            self.nameRow.addWidget(self.configurationNameLabel)
            self.configurationName = QtGui.QLineEdit()
            self.configurationName.setToolTip(\
"Configuration name will be the name given to \n\
the Enumeration property created and to the Group \n\
all the properties go into.")
            self.configurationName.setText(self.configuration["name"])
            self.configurationName.selectAll()
            self.configurationName.textChanged.connect(self.updateDict)
            self.nameRow.addWidget(self.configurationName)
            self.enumCountLabel = QtGui.QLabel("Enum count:")
            self.enumCount = QtGui.QSpinBox()
            self.enumCount.setMinimum(2)
            self.enumCount.setMaximum(100)
            self.enumCount.setSingleStep(1)
            self.enumCount.setValue(self.configuration["enumCount"])
            self.enumCount.valueChanged.connect(self.updateDict)
            self.enumCount.setToolTip( \
"This is the number of configuration options you \n\
will have, for example: small, medium, large would \n\
be 3.")
            self.nameRow.addWidget(self.enumCountLabel)
            self.nameRow.addWidget(self.enumCount)
            self.variableCountLabel = QtGui.QLabel("Variable count:")
            self.nameRow.addWidget(self.variableCountLabel)
            self.variableCount = QtGui.QSpinBox()
            self.variableCount.setMinimum(2)
            self.variableCount.setMaximum(100)
            self.variableCount.setSingleStep(1)
            self.variableCount.setValue(self.configuration["variableCount"])
            self.variableCount.valueChanged.connect(self.updateDict)
            self.variableCount.setToolTip( \
"This is the number of variables you will have \n\
in the configuration.  For example, if you want \n\
Height, Width, and Length, enter 3 here.")
            self.nameRow.addWidget(self.variableCount)

            self.grid_scroller = QtGui.QScrollArea()
            self.gridLayout = QtGui.QGridLayout()
            lay.addWidget(self.grid_scroller)
            #lay.addLayout(self.gridLayout)
            self.gridWidget= QtGui.QWidget()
            self.gridWidget.setLayout(self.gridLayout)
            self.grid_scroller.setWidget(self.gridWidget)
            self.grid_scroller.setWidgetResizable(True)
            self.setupGrid()
            self.buttonLayout = QtGui.QHBoxLayout()
            lay.addLayout(self.buttonLayout)
            self.buttons = QtGui.QDialogButtonBox(QtGui.QDialogButtonBox.Ok.__or__(QtGui.QDialogButtonBox.Cancel),\
                QtCore.Qt.Horizontal, self)
            self.buttons.accepted.connect(self.accept)
            self.buttons.rejected.connect(self.reject)
            self.helpCheckBox = QtGui.QCheckBox("Show help")
            self.helpCheckBox.setChecked(False)
            self.helpCheckBox.clicked.connect(self.showHelp)
            self.buttonLayout.addWidget(self.helpCheckBox)
            self.buttonLayout.addWidget(self.buttons)
            self.helpLabel = QtGui.QLabel("Help goes here.")
            self.setupHelpText()
            self.scroll_area = QtGui.QScrollArea()
            lay.addWidget(self.scroll_area)
            self.scroll_area.setWidget(self.helpLabel)
            self.scroll_area.setVisible(False)

            if hasConfig:
                self.fillUpLineEdits()

        def setupHelpText(self):
            txt = """\
A configuration is a set of properties that work together to allow you to set multiple
properties by selecting the configuration you want in an enumeration property.  The
enumeration property is at the heart of the configuration.  The Configuration name: field
will be the name of this enumeration property.  It will also be the name of the group that
the variable properties go into and the name of another group + the word "Lists" that the
list properties will go into.

For example, if the name of the configuration is "Configuration" then you will have a group
named "Configuration" and inside that group an Enumeration property also named "Configuration".
Plus, you will have another group named "Configuration Lists" and inside that group will be a
number of FloatList properties, one for each variable you have.  If you have these 3 variables:
"Height", "Width", and "Length", then in the Configuration group you will have 3 Float properties
of the same name and in the Configration List group there will be "Height List", "Width List",
and "Length List", all FloatList types.

We have 3 different property types: 1) the enumeration property that serves as the configuration
selector; 2) the variable properties (whose names are in the left column, e.g. Height, or Radius);
and 3) the list properties that hold the values the variable properties index into based on which
configuration has been selected.  All variable properties are of type Float and all list properties
are of type FloatList.  (You can replace them with Integer or String property types if you like
after building the configuration by deleting them and adding new properties with the same name,
but if you use the configuration editor to edit the configuration later they will be replaced
again with Float and FloatList types.)

Enum count is how many enums we have in this configuration.  The default is 5, which are "Extra
Small", "Small", "Medium", "Large", and "Extra Large".  "Select size" is not really an enum, but
it will go into the enumeration as a default message to the user.  Edit this so it makes sense
for the enums you are using.  Edit all of these enums by changing their text.  You can remove some
by reducing the Enum count, which can be anywhere from 2 to 100.  You must have at least 2 enums
in the configuration.  Note: when you reduct Enum count or Variable count you lose those rows or
columns, including any data contained in the cells, even if you increase the count afterwards.
When you increase the count you get another row or column with generic names like Variable5 or
Enum7.

Enter the values in the cells that you want for each enum and variable.  In the example default
configuration you have Height, for example.  If you want the Height for the Extra Small enum to
be 2, enter 2 in the cell that aligns with Height and Extra Small.  Any cells left blank will be
filled with the value from the first cell in that row, or 0.0 if it is also blank.

Note: when the "Select size" enum is selected in the enumeration property all of the variable
values will be the value from the first enum, so that it won't break your model until you can
select one of the enums.  Select size is actually an additional extra set of values added to the
ends of the List properties.  You can manually edit these later if you want different defaults.
Your manually edited defaults will not be changed by the editor unless you also change the
number of enums during the edit.

You may apply a configuration to an existing object, such as a Part::Cylinder, and if your variable
names are the same as existing properties, those properties will be incorporated into the configuration.

You may have multiple configurations in the same object, but if you do so you should ensure none of
the variable are the same or else there will be a conflict and the new properties will overwrite the
existing ones.  It is recommended to only have 1 configuration per object.

Variable count is how many variables to have in the configuration.  By default we have 3.  These are:
"Height", "Length", and "Radius".  This are likely not to be the names you will want for your
configuration.  They are just there as placeholders to serve as examples in the default configuration.
You can add more or remove some by changing the Variable count value.

If you click Cancel your changes will be discarded.  If you click OK your configuration will be added
to the selected object.  ANY EXISTING PROPERTIES of the same names WILL BE REPLACED.  But have no fear,
you can use Undo to revert all your changes to the selected object.

"""
            self.helpLabel.setText(txt)

        def showHelp(self):
            self.scroll_area.setVisible(self.helpCheckBox.isChecked())

        def eventFilter(self, obj, event):
            if event.type() == QtGui.QKeyEvent.KeyPress:
                if bool(event.modifiers() & QtCore.Qt.ControlModifier and event.key() == QtCore.Qt.Key_Tab):
                    self.curLineEdit = obj
                    self.handleCtrlTab(False)
                    return True  # Event handled

                elif bool(event.modifiers() & QtCore.Qt.ControlModifier and event.key() == QtCore.Qt.Key_Backtab):
                    self.curLineEdit = obj
                    self.handleCtrlTab(True)
                    return True  # Event handled

            return super().eventFilter(obj, event)

        def handleCtrlTab(self, bShift = False):
            row,col = self.getRowColFromObjectName(self.curLineEdit.objectName())
            objName = f"{row + 1}_{col}" if not bShift else f"{row - 1}_{col}"
            next = self.getLineEditFromConfiguration(objName, bCreate = False)
            if not next:
                return
            else:
                next.setFocus()


        def getLineEditFromConfiguration(self, objName, bCreate = True):
            """get the line edit objName from dictionary if it exists, else created it"""
            lineEdit = None
            for name,obj in self.configuration["lineEdits"].items():
                if name == objName:
                    lineEdit = obj
                    break
            if not lineEdit and bCreate:
                lineEdit = QtGui.QLineEdit()
                lineEdit.setObjectName(objName)
                lineEdit.installEventFilter(self)
                lineEdit.setToolTip("Tab -> next column\nCtrl+Tab -> next row\nCtrl+Shift+Tab ->previous row\nShift+Tab -> previous column")
            elif not bCreate and not lineEdit:
                return None
            self.configuration["lineEdits"][objName] = lineEdit
            return lineEdit

        def addToGrid(self, lineEdit, row, col):
            """add the LineEdit to the grid at row, col"""
            def trigger(objName):
                self.lineEditTextChanged(objName)
            self.gridLayout.addWidget(lineEdit, row, col)
            label = ""
            if row == 0:
                try:
                    label = self.configuration["enums"][col]
                except:
                    label = f"Enum{col}"
                    self.configuration["enums"].append(f"Enum{col}")
            elif col == 0:
                try:
                    label = self.configuration["variables"][row-1]
                except:
                    self.configuration["variables"].append(f"Variable{row}")
                    label = f"Variable{row}"
            lineEdit.setText(label)
            lineEdit.textChanged.connect(lambda text,name=lineEdit.objectName(): trigger(name))
            self.gridLayout.addWidget(lineEdit,row,col)
            self.update()
            FreeCADGui.updateGui()

        def updateTabOrders(self):
            """update the tab orders when adding/removing lineEdit to/from grid"""
            def custom_sort(s):
                # Split the string into parts
                parts = s.split('_')

                # Convert the parts to integers
                x = int(parts[0])
                y = int(parts[1])

                # Combine them using a formula
                return x * 100 + y

            names = {}
            for name,obj in self.configuration["lineEdits"].items():
                names[name] = obj.objectName()
            names = sorted(names, key=custom_sort)
            edits = [self.configuration["lineEdits"][name] for name in names]
            for ii in range(len(edits)-1):
                self.setTabOrder(edits[ii], edits[ii+1])

        def removeFromGrid(self, le):
            """remove the line edit from the grid and from the dictionary"""

            if le.objectName() in self.configuration["lineEdits"].keys():
                val = self.configuration["lineEdits"].pop(le.objectName())
            row,col = self.getRowColFromObjectName(le.objectName())
            widget = self.gridLayout.itemAtPosition(row,col)
            if widget:
                widget.widget().deleteLater()
            self.update()
            FreeCADGui.updateGui()

        def setupGrid(self):
            """setup the grid based on the values in self.configuration dictionary"""
            for row in range(self.configuration["variableCount"]+1):
                for col in range(self.configuration["enumCount"]+1):
                    lineEdit = self.getLineEditFromConfiguration(f"{row}_{col}")
                    self.addToGrid(lineEdit, row, col)

        def lineEditTextChanged(self, lineEditObjectName):
            lineEdit = self.getLineEditFromConfiguration(lineEditObjectName)
            row,col = self.getRowColFromObjectName(lineEditObjectName)
            if row == 0:
                self.configuration["enums"][col] = lineEdit.text()
            elif col == 0:
                self.configuration["variables"][row-1] = lineEdit.text()

        def getRowColFromObjectName(self, objName):
            """returns a tuple (row,col) gotten from the line edit object name
               which is always in the form of row_col"""
            row,col = objName.split("_")
            row = int(row)
            col = int(col)
            return (row,col)

        def isOutOfBounds(self, lineEdit):
            """check if this line edit object needs to be removed from the grid
               by comparing its row,col to enum count and variable count"""
            row,col = self.getRowColFromObjectName(lineEdit.objectName())
            enums = self.enumCount.value()
            variables = self.variableCount.value()
            if col  > enums:
                return True
            if row  > variables:
                return True
            return False

        def updateDict(self):
            """called only when the enum count or variable count changes
               in which cases we need to update the grid of line edits
               updates the dictionary (self.configuration) based on values in form"""
            self.configuration["name"] = self.configurationName.text()
            self.configuration["enumCount"] = self.enumCount.value()
            self.configuration["variableCount"] = self.variableCount.value()

            lineEditsToRemove = [le for le in self.configuration["lineEdits"].values() if self.isOutOfBounds(le)]
            for le in lineEditsToRemove:
                row,col = self.getRowColFromObjectName(le.objectName())
                if row == 0:
                    self.configuration["enums"].pop()
                if col == 0:
                    self.configuration["variables"].pop()
                self.removeFromGrid(le)
            # if lineEditsToRemove:
            #     return
            # now we need to see if we need to add any rows or columns
            numRows = len(self.configuration["variables"])
            numCols = len(self.configuration["enums"])
            enums = self.enumCount.value()
            variables = self.variableCount.value()

            while numCols < enums + 1:
                #need to add a new column, so for each row we add one
                for row in range(numRows+1):
                    lineEdit = self.getLineEditFromConfiguration(f"{row}_{numCols}")
                    self.addToGrid(lineEdit, row, numCols)
                numCols = len(self.configuration["enums"])

            while numRows < variables:
                #need to a new row, so for each column we add one
                for col in range(numCols):
                    lineEdit = self.getLineEditFromConfiguration(f"{numRows+1}_{col}")
                    self.addToGrid(lineEdit, numRows+1, col)
                numRows = len(self.configuration["variables"])
            self.updateTabOrders()

        def getRowValues(self,row):
            """get the line edit values in row as a list"""
            ret = []
            for col,enum in enumerate(self.configuration["enums"]):
                objName = f"{row+1}_{col+1}"
                lineEdit = self.getLineEditFromConfiguration(objName)
                val = 0
                try:
                    val = float(lineEdit.text())
                except:
                    if lineEdit.text():
                        FreeCAD.Console.PrintWarning(f"Couldn't convert to float: {lineEdit.text()} row,col = {row},{col}\n")
                    else:
                        #take value from first cell in row and use that for default
                        firstCell = self.getLineEditFromConfiguration(f"{row+1}_{1}")
                        try:
                            val = float(firstCell.text())
                        except:
                            val = 0
                ret.append(val)
            return ret

        def setConfiguration(self):
            """setup the configuration"""
            dd = self.dd
            name = self.configuration["name"]
            if hasattr(dd,name):
                try:
                    dd.removeProperty(name)
                except:
                    FreeCAD.Console.PrintWarning(f"Unable to remove property: {name}\n")
            if not hasattr(dd,name):
                dd.addProperty("App::PropertyEnumeration",name,name,"Configuration enumeration")
            setattr(dd,name,self.configuration["enums"])
            for row,var in enumerate(self.configuration["variables"]):
                if hasattr(dd,f"{var}List"):
                    try:
                        dd.removeProperty(f"{var}List")
                        FreeCAD.Console.PrintMessage(f"Removed property {var}List\n")
                    except:
                        FreeCAD.Console.PrintWarning(f"Unable to remove property: {var}List\n")
                if not hasattr(dd,f"{var}List"):
                    dd.addProperty("App::PropertyFloatList",f"{var}List",f"{name}Lists",f"List property for {var}")
                    FreeCAD.Console.PrintMessage(f"Added property {var}List\n")
                setattr(dd,f"{var}List", self.getRowValues(row))
                if hasattr(dd,var):
                    try:
                        dd.removeProperty(var)
                        FreeCAD.Console.PrintMessage(f"Removed property {var}\n")
                    except:
                        FreeCAD.Console.PrintWarning(f"Unable to remove property: {var}\n")
                if not hasattr(dd,var):
                    dd.addProperty("App::PropertyFloat",var,name,"Property to link to")
                    FreeCAD.Console.PrintMessage(f"Added property {var}\n")
                dd.setExpression(var,f"{dd.Label}.<<{dd.Label}>>.{var}List[<<{dd.Label}>>.{name}-1]")

        def getConfigurationFromObject(self):
            """return True if we imported one from an object, else False if this is a new configuration"""
            dd = self.dd
            ignored = ["MapMode"]
            props = [prop for prop in dd.PropertiesList if "Enumeration" in dd.getTypeIdOfProperty(prop) and prop not in ignored]

            if len(props) >= 1:
                default_item = 0
                props = ["New configuration"] + props
                prop, ok = QtGui.QInputDialog.getItem(self, "Select configuration", \
                                                      "Choose an enumeration to edit or create a new one\n (Cancel for a new default configuration)",\
                                                       props, default_item, editable=False)
                if not ok or prop == props[0]:
                    self.makeDefaultConfiguration()
                    return False
                else:
                    self.importConfiguration(prop)
                    return True

            else: #no existing enumerations
                self.makeDefaultConfiguration()
                return False

        def importConfiguration(self,prop):
            """imports the configuration from the object where prop is the name of the enumeration"""
            self.configuration["name"] = prop
            self.configuration["enums"] = self.dd.getEnumerationsOfProperty(prop)
            vars = [prop2 for prop2 in self.dd.PropertiesList if hasattr(self.dd,f"{prop2}List")]
            #lists = [prop for prop in dd.PropertiesList if hasattr(dd,prop[:-4])] #drop List from end of property name
            self.configuration["variables"] = vars
            self.configuration["lineEdits"] = {}
            self.configuration["enumCount"] = len(self.configuration["enums"])-1
            self.configuration["variableCount"] = len(vars)

        def makeDefaultConfiguration(self):
            self.configuration["name"] = "Configuration"
            self.configuration["enumCount"] = 5
            self.configuration["variableCount"] = 3
            self.configuration["enums"] = ["Select size","Extra Small","Small","Medium",\
                                        "Large","Extra Large"]
            self.configuration["variables"] = ["Length", "Height", "Radius"]
            self.configuration["lineEdits"] = {}

        def fillUpLineEdits(self):
            """called from __init__() only if dd object has a configuration already,
            so we are going to fill in the Line Edits from that data"""
            #look for List properties
            for var in self.configuration["variables"]:
                lists = [prop for prop in self.dd.PropertiesList if prop == f"{var}List"]
                for ls in lists:
                    values = getattr(self.dd, ls) #e.g. HeightList = [10,20,30], now values = [10,20,30]
                    row = self.configuration["variables"].index(var)
                    for col,val in enumerate(values):
                        lineEdit = self.getLineEditFromConfiguration(f"{row+1}_{col+1}")
                        lineEdit.setText(str(round(val,6)))

        def accept(self):
            self.dd.Document.openTransaction("Create/Edit Configuration")
            self.setConfiguration()
            self.dd.Document.commitTransaction()
            super().accept()

        def reject(self):
            super().reject()


    def GetResources(self):
        return {'Pixmap'  : os.path.join( iconPath , 'DynamicDataCreateConfiguration.svg'),
                'MenuText': "Create/Edit Con&figuration",
                'Accel'   : "Ctrl+Shift+D,F",
                'ToolTip' : "Create or edit an existing configuration in the selected object"}

    def __init__(self):
        self.props = []
        self.obj = None

    def Activated(self):
        doc = FreeCAD.ActiveDocument
        dlg = self.DynamicDataConfigurationDlg(self.obj) #self.obj is the selected object
        dlg.props = self.props
        dlg.exec_()
        doc.recompute()
        return

    def IsActive(self):
        if not FreeCAD.ActiveDocument:
            return False
        selection = Gui.Selection.getSelection()
        if len(selection) == 1:
            self.obj = selection[0]
            return True
        #where nothing is selected and there is only one dd object, use that object
        if len(selection) == 0:
            dds = [obj for obj in FreeCAD.ActiveDocument.Objects if hasattr(obj,"DynamicData")]
            if len(dds) == 1:
                self.obj = dds[0]
                return True
        return False


#Gui.addCommand("DynamicDataCreateConfiguration", DynamicDataCreateConfigurationCommandClass())


####################################################################################
# Edit an existing Enumeration property

class DynamicDataEditEnumerationCommandClass(DynamicDataBaseCommandClass):
    """Edit Enumeration command"""

    class DynamicDataEnumerationDlg(QtGui.QDialog):
        def __init__(self,dd,props):
            super(DynamicDataEditEnumerationCommandClass.DynamicDataEnumerationDlg, self).__init__(Gui.getMainWindow())
            self.dd = dd
            self.ok = False
            self.props = props
            self.items = []
            self.enumerations = {}
            self.setupEnumerations()
            self.setAttribute(QtCore.Qt.WA_WindowPropagation, True)
            self.setWindowTitle(f"DynamicData v{__version__} Enumeration Editor")
            lay = QtGui.QVBoxLayout(self)
            self.setLayout(lay)
            self.propertiesLabel = QtGui.QLabel("Enumeration Properties:")
            self.propertiesListBox = QtGui.QListWidget(self)

            for prop in self.props:
                item = QtGui.QListWidgetItem(prop)
                self.items.append(item)
                self.propertiesListBox.addItem(item)

            self.propertiesListBox.setSelectionMode(QtGui.QListWidget.SingleSelection)
            self.propertiesListBox.itemClicked.connect(self.handlePropertiesListBoxItemClicked)
            if self.items:
                self.propertiesListBox.setCurrentItem(self.items[0])
            lay.addWidget(self.propertiesLabel)
            lay.addWidget(self.propertiesListBox)
            self.textEditLabel = QtGui.QLabel("Edit the selected property by typing here:")
            lay.addWidget(self.textEditLabel)

            self.textEdit = QtGui.QPlainTextEdit()
            self.textEdit.textChanged.connect(self.textChanged)
            lay.addWidget(self.textEdit)
            self.buttons = QtGui.QDialogButtonBox(QtGui.QDialogButtonBox.Ok.__or__(QtGui.QDialogButtonBox.Cancel),\
                QtCore.Qt.Horizontal, self)
            self.buttons.accepted.connect(self.accept)
            self.buttons.rejected.connect(self.reject)
            lay.addWidget(self.buttons)
            self.setupTextEdit()

        def handlePropertiesListBoxItemClicked(self, item):
            """a new enumeration property was selected, so set the QPlainTextEdit"""
            self.updateTextEdit()

        def textChanged(self):
            """The QPlainTextEdit changed, so update enums"""
            self.updateEnumerations()

        def setupEnumerations(self):
            """setup enums from the dd object enumerations"""
            for prop in self.props:
                if not prop in self.enumerations:
                    self.enumerations[prop] = self.dd.getEnumerationsOfProperty(prop)

        def updateEnumerations(self):
            """update enums from QPlainTextEdit"""
            prop = self.getCurrentProp()
            self.enumerations[prop] = self.getTextEditStrings()

        def getCurrentProp(self):
            return self.props[self.propertiesListBox.currentRow()]

        def setupTextEdit(self):
            """puts the text into the QPlainTextEdit from the dd object enumeration properties"""
            if self.props:
                prop = self.props[self.propertiesListBox.currentRow()]
                enums = self.dd.getEnumerationsOfProperty(prop)
                textString = "\n".join(enums)
                self.textEdit.setPlainText(textString)

        def updateTextEdit(self):
            """update the QPlainTextEdit from enums"""
            prop = self.props[self.propertiesListBox.currentRow()]
            enums = self.enumerations[prop]
            textString = "\n".join(enums)
            self.textEdit.setPlainText(textString)

        def getTextEditStrings(self):
            """return the text edit contents as a list of strings"""
            txt = self.textEdit.toPlainText()
            split_text = txt.split("\n")
            return split_text

        def accept(self):
            self.ok = True
            super().accept()

        def reject(self):
            super().reject()


    def GetResources(self):
        return {'Pixmap'  : os.path.join( iconPath , 'DynamicDataEditEnumerations.svg'),
                'MenuText': "&Edit Enumerations",
                'Accel'   : "Ctrl+Shift+D,E",
                'ToolTip' : "Edit properties of type Enumeration in selected object"}

    def __init__(self):
        self.props = []
        self.obj = None

    def Activated(self):
        doc = FreeCAD.ActiveDocument
        if not self.props:
            FreeCAD.Console.PrintError("DynamicData: Error, no property of type \
Enumeration to edit.  Create one first, and then try again.\n")
            return

        dlg = self.DynamicDataEnumerationDlg(self.obj, self.props) #the dd object
        dlg.props = self.props
        dlg.exec_()
        if dlg.ok:
            doc.openTransaction("Edit Enumeration")
            self.setEnumerations(dlg.enumerations)
            doc.commitTransaction()
        doc.recompute()
        return

    def setEnumerations(self, enum_dict):
        """set the properties of type Enumeration of the dd object from the dictionary enum_dict"""
        dd = self.obj
        for k,v in enum_dict.items():
            setattr(dd,k,v)

    def getEnumerations(self, dd):
        """get the properties of type Enumeration in the selected object
           return the list of such properties or [] if none.  We don't verify
           this is a dd object because we will support all objects, but we will
           ignore some known enumeration properties, such as MapMode"""

        ignored = ["MapMode"]
        self.props = [prop for prop in dd.PropertiesList if bool (not prop in ignored and "App::PropertyEnumeration" in dd.getTypeIdOfProperty(prop))]
        return self.props

    def IsActive(self):
        if not FreeCAD.ActiveDocument:
            return False
        selection = Gui.Selection.getSelection()
        if len(selection) == 1 and self.getEnumerations(selection[0]):
            self.obj = selection[0]
            return True
        #where nothing is selected and there is only one dd object, use that object if it has an enumeration property
        if len(selection) == 0:
            dds = [obj for obj in FreeCAD.ActiveDocument.Objects if hasattr(obj,"DynamicData")]
            if len(dds) == 1:
                self.obj = dds[0]
                if self.getEnumerations(self.obj):
                    return True
        return False


#Gui.addCommand("DynamicDataEditEnumeration", DynamicDataEditEnumerationCommandClass())

####################################################################################
# a dialog for the Quantity property unit editor

class QuantityPropertyEditor(QtWidgets.QDialog):
    DIMENSIONS = [
        ("Length", "L", "mm"),
        ("Mass", "M", "kg"),
        ("Time", "T", "s"),
        ("Electric current", "I", "A"),
        ("Temperature", "Θ", "K"),
        ("Amount of substance", "N", "mol"),
        ("Luminous intensity", "J", "cd"),
        ("Angle", "A", "deg"),
    ]

    def __init__(self, obj, propertyName, cmd, parent=None):
        super().__init__(parent)

        self.obj = obj
        self.cmd = cmd
        self.propertyName = propertyName
        self._updating = False

        original = getattr(obj, propertyName)
        self.originalExpression = str(original)
        self.originalValue = original.Value
        self.originalSignature = tuple(original.Unit.Signature)

        # The most recently evaluated, valid numerical magnitude.
        self.currentValue = self.originalValue

        self.setWindowTitle(f"Editing {self.propertyName}")
        self.setMinimumWidth(470)

        self._buildUi()
        self._connectSignals()
        self.reset()
        self._onModeChanged(True)

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------

    def _buildUi(self):
        layout = QtWidgets.QVBoxLayout(self)

        self.modeGroup = QtWidgets.QGroupBox("Editing mode")
        modeLayout = QtWidgets.QHBoxLayout(self.modeGroup)

        self.expressionModeButton = QtWidgets.QRadioButton(
            "Edit quantity expression"
        )
        self.dimensionModeButton = QtWidgets.QRadioButton(
            "Edit dimensions"
        )

        self.expressionModeButton.setChecked(True)

        modeLayout.addWidget(self.expressionModeButton)
        modeLayout.addWidget(self.dimensionModeButton)

        layout.addWidget(self.modeGroup)

        expressionLayout = QtWidgets.QFormLayout()

        self.expressionEdit = QtWidgets.QLineEdit()
        expressionLayout.addRow(
            "Quantity expression:",
            self.expressionEdit
        )

        #will indicate if this property is uneditable because it is bound by an expression
        self.expressionStatusLabel = QtWidgets.QLabel()
        expressionLayout.addWidget(self.expressionStatusLabel)
        self.expressionStatusLabel.setStyleSheet("color: #c0392b;")

        outexpr = self.cmd.getOutExpr(self.obj, self.propertyName)

        if outexpr != "":
            self.expressionStatusLabel.setText(f"""{self.propertyName} cannot be edited because it is bound by an expression:
"{outexpr}".
Clear that first and try again.""")

        layout.addLayout(expressionLayout)

        dimensionsGroup = QtWidgets.QGroupBox("Fundamental dimensions")
        dimensionsLayout = QtWidgets.QGridLayout(dimensionsGroup)

        self.exponentSpins = []

        for i, (name, symbol, unit) in enumerate(self.DIMENSIONS):
            label = QtWidgets.QLabel(
                f"{name} ({symbol})"
            )

            spin = QtWidgets.QSpinBox()
            spin.setRange(-127, 127)
            spin.setAlignment(QtCore.Qt.AlignRight)

            dimensionsLayout.addWidget(label, i, 0)
            dimensionsLayout.addWidget(spin, i, 1)

            self.exponentSpins.append(spin)

        layout.addWidget(dimensionsGroup)

        infoGroup = QtWidgets.QGroupBox("Unit information")
        infoLayout = QtWidgets.QFormLayout(infoGroup)

        self.typeLabel = QtWidgets.QLabel()
        self.formulaLabel = QtWidgets.QLabel()
        self.signatureLabel = QtWidgets.QLabel()

        self.signatureLabel.setTextInteractionFlags(
            QtCore.Qt.TextSelectableByMouse
        )

        infoLayout.addRow("Physical type:", self.typeLabel)
        infoLayout.addRow("Dimensional formula:", self.formulaLabel)
        infoLayout.addRow("Signature:", self.signatureLabel)
        self.quantityLabel = QtWidgets.QLabel()
        self.quantityLabel.setTextInteractionFlags(
            QtCore.Qt.TextSelectableByMouse
        )
        infoLayout.addRow("Evaluated quantity:", self.quantityLabel)

        layout.addWidget(infoGroup)

        self.statusLabel = QtWidgets.QLabel()
        self.statusLabel.setWordWrap(True)
        self.statusLabel.setMinimumHeight(28)
        layout.addWidget(self.statusLabel)

        buttonLayout = QtWidgets.QHBoxLayout()
        buttonLayout.addStretch()

        self.resetButton = QtWidgets.QPushButton("Reset")
        self.buttonBox = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok
            | QtWidgets.QDialogButtonBox.Cancel
        )

        buttonLayout.addWidget(self.resetButton)
        buttonLayout.addWidget(self.buttonBox)

        layout.addLayout(buttonLayout)

    def _connectSignals(self):
        self.expressionModeButton.toggled.connect(
            self._onModeChanged
        )
        self.dimensionModeButton.toggled.connect(
            self._onModeChanged
        )

        self.expressionEdit.textChanged.connect(
            self._onExpressionChanged
        )

        for spin in self.exponentSpins:
            spin.valueChanged.connect(
                self._onDimensionsChanged
            )

        self.resetButton.clicked.connect(self.reset)
        self.buttonBox.accepted.connect(self.accept)
        self.buttonBox.rejected.connect(self.reject)

    # ------------------------------------------------------------------
    # Quantity and unit helpers
    # ------------------------------------------------------------------

    def _evaluateExpression(self, expression):
        quantity = App.Units.Quantity(expression)

        return (
            quantity,
            quantity.Value,
            quantity.Unit,
            tuple(quantity.Unit.Signature)
        )

    def _getSignature(self):
        return tuple(
            spin.value() for spin in self.exponentSpins
        )

    def _setSignature(self, signature):
        self._updating = True
        blockers = [
            QtCore.QSignalBlocker(spin)
            for spin in self.exponentSpins
        ]

        try:
            for spin, exponent in zip(
                self.exponentSpins, signature
            ):
                spin.setValue(exponent)
        finally:
            del blockers
            self._updating = False

        self._updateUnitInformation()

    def _makeUnitExpression(self, signature):
        """
        build a parser-friendly unit expression from the
        FreeCAD fundamental dimension signature.
        """
        numerator = []
        denominator = []

        for exponent, (_, _, symbol) in zip(
            signature, self.DIMENSIONS
        ):
            if exponent == 0:
                continue

            power = abs(exponent)

            if power == 1:
                factor = symbol
            else:
                factor = f"{symbol}^{power}"

            # a negative value indicates this dimension is in the denominator
            if exponent > 0:
                numerator.append(factor)
            else:
                denominator.append(factor)

        if not numerator:
            numerator.append("1")

        unitExpression = "*".join(numerator)

        if denominator:
            unitExpression += "/" + "*".join(denominator)

        return unitExpression

    def _formatExpression(self, value, signature):
        valueText = format(value, ".15g")
        unitText = self._makeUnitExpression(signature)

        if unitText == "1":
            return valueText

        return f"{valueText} {unitText}"

    # ------------------------------------------------------------------
    # Unit information display
    # ------------------------------------------------------------------

    def _updateUnitInformation(self):
        signature = self._getSignature()
        unit = App.Units.Unit(*signature)
        """
        See https://wiki.freecad.org/Quantity
        Units have some combination of these 8 dimensions in FreeCAD:
        Length (mm), Mass (kg), Time (s), Current (A),
        Temperature (K), Amount (mol), Luminosity (cd), and Angle (rad)
        These are represented by the following symbols.
        """
        symbols = [
            "L", "M", "T", "I", "Θ", "N", "J", "A"
        ]

        terms = []

        for symbol, exponent in zip(symbols, signature):
            if exponent == 0:
                continue

            if exponent == 1:
                terms.append(symbol)
            else:
                terms.append(f"{symbol}^{exponent}")

        formula = " ".join(terms) if terms else "1"

        self.typeLabel.setText(str(unit.Type))
        self.formulaLabel.setText(formula)
        self.signatureLabel.setText(str(signature))
        try:
            quantity, value, unit, signature = self._evaluateExpression(self.expressionEdit.text())
        except Exception as exc:
            self._showError(str(exc))
            return
        self.quantityLabel.setText(str(quantity))

    # ------------------------------------------------------------------
    # Expression-editing mode
    # ------------------------------------------------------------------

    def _onExpressionChanged(self, expression):
        if self._updating or not self.expressionModeButton.isChecked():
            return

        expression = expression.strip()

        if not expression:
            self._showError("Enter a quantity expression.")
            return

        try:
            quantity, value, unit, signature = self._evaluateExpression(
                expression
            )
        except Exception as exc:
            self._showError(str(exc))
            return

        self.currentValue = value
        self.quantityLabel.setText(str(quantity))
        self._setSignature(signature)
        self._showSuccess()

    # ------------------------------------------------------------------
    # Dimension-editing mode
    # ------------------------------------------------------------------

    def _onDimensionsChanged(self, _value):
        if self._updating or self.expressionModeButton.isChecked():
            return

        signature = self._getSignature()

        self._updateUnitInformation()

        expression = self._formatExpression(
            self.currentValue, signature
        )

        self._updating = True
        self.expressionEdit.setText(expression)
        self._updating = False

        self._showSuccess()

    # ------------------------------------------------------------------
    # Mode switching
    # ------------------------------------------------------------------

    def _onModeChanged(self, checked):
        if not checked or self._updating:
            return

        expressionMode = self.expressionModeButton.isChecked()

        self.expressionEdit.setReadOnly(not expressionMode)

        for spin in self.exponentSpins:
            spin.setReadOnly(expressionMode)

        if expressionMode:
            self._onExpressionChanged(
                self.expressionEdit.text()
            )
        else:
            self._updateUnitInformation()
    # ------------------------------------------------------------------
    # Status messages
    # ------------------------------------------------------------------

    def _showError(self, message):
        self.statusLabel.setText(message)
        self.statusLabel.setStyleSheet(
            "color: #c0392b;"
        )

    def _showSuccess(self):
        self.statusLabel.clear()
        self.statusLabel.setStyleSheet("")

    # ------------------------------------------------------------------
    # Reset and accept
    # ------------------------------------------------------------------

    def reset(self):
        self._updating = True

        self.expressionModeButton.setChecked(True)
        self.expressionEdit.setReadOnly(False)

        for spin in self.exponentSpins:
            spin.setReadOnly(True)

        self.expressionEdit.setText(
            self.originalExpression
        )

        self._updating = False

        self.currentValue = self.originalValue
        self._setSignature(self.originalSignature)
        self._showSuccess()

    def accept(self):
        expression = self.expressionEdit.text().strip()

        try:
            quantity, value, unit, signature = self._evaluateExpression(expression)
        except Exception as exc:
            self._showError(str(exc))
            return

        try:
            setattr(self.obj, self.propertyName, unit)
            setattr(self.obj, self.propertyName, expression)
        except Exception as exc:
            self._showError(str(exc))
            return

        super().accept()
####################################################################################
# Container class for dd objects
# If this is used you lose compatibility for sharing files with users who
# do not have DynamicData workbench installed
#
# It addresses a bug in the App::PropertyQuantity property class in FreeCAD
# where custom unit types are not saved to disk.  Such properties will revert back
# to default float types when the files containing them are restored.  This class
# works around that issue by creating a string property to save the values for all
# properties of this type.  Dynamic Data manages this string's value during normal
# operation, and then when the document is restoring from disk Dynamic Data steps in
# and restores the custom units.

class Container:

    def __init__(self, obj):
        obj.Proxy = self
        self.updating = False
        self.quantity_dictionary = {}
        self.dictionary_version = None

    def containerInstalled(self, fp):
        """container was installed to existing object, so we need to setup the
        dictionary so it contains all the Quantity properties"""
        for prop in fp.PropertiesList:
            if fp.getTypeIdOfProperty(prop) == "App::PropertyQuantity":
                self.createQuantityString(fp, prop)


    def createQuantityString(self, fp, prop):
        """Create/update the JSON property used to serialize Quantity properties."""

        if "DynamicDataQuantityData" not in fp.PropertiesList:
            fp.addProperty(
                "App::PropertyString",
                "DynamicDataQuantityData",
                "Base",
                "JSON data to hold App::PropertyQuantity data for serialization"
            )

            pg = FreeCAD.ParamGet(
                "User parameter:BaseApp/Preferences/Mod/DynamicData"
            )

            if pg.GetBool("HideQuantityData", False):
                fp.setEditorMode("DynamicDataQuantityData", 2)

        self.quantity_dictionary["Version"] = version
        self.quantity_dictionary[prop] = str(getattr(fp, prop))

        self.updating = True
        try:
            fp.DynamicDataQuantityData = json.dumps(self.quantity_dictionary)
        finally:
            self.updating = False

    def getOutExpr(self, fp, prop):
        """get the expression set for this property, if any"""
        #expr will be a list of tuples[(propname, expression)]
        expressions = fp.ExpressionEngine
        expr = ""
        for expression in expressions:
            if prop == expression[0]:
                expr = expression[1]
        return expr

    def updateTooltips(self, fp):
        """update all dynamic tooltips"""

        for prop in fp.PropertiesList:

            tooltip = fp.getDocumentationOfProperty(prop)
            #looking for all instances of [format:value] where value is optional, whitespace allowed
            #examples: [km/s:32.5] (32.5 gets replaced if the value changes); [mph:]
            brackets = re.findall(r'\[\s*[^:\[\]\s][^:\[\]]*:[^\[\]]*\]', tooltip)
            replacements = []
            for bracket in brackets:
                stripped = bracket[1:-1]
                format,value = stripped.split(":", 1)
                #custom formulae begin with =, e.g. show mm as inches [=*25.4:]
                ismath = bool(format.strip().startswith("="))
                if ismath:
                    try:
                        unitlessval = getattr(fp,prop).Value
                        asformula = fp.evalExpression(str(unitlessval) + format.strip()[1:])
                        replacements.append(f"[{format}: {asformula}]")
                    except Exception as exc:

                        FreeCAD.Console.PrintWarning(
                            f"DynamicData: {fp}, unable to convert property {prop} "
                            f"using {bracket}: {exc}\n"
                        )
                        replacements.append(f"[{format}: Invalid]")
                else: #not a custom formula, but a unit type
                    try:
                        value = FreeCAD.Units.Quantity(getattr(fp, prop)).getValueAs(format).UserString
                        replacements.append(f"[{format}: {value}]")
                    except Exception as exc:

                        FreeCAD.Console.PrintWarning(
                            f"DynamicData: {fp}, unable to convert property {prop} "
                            f"using {bracket}: {exc}\n"
                        )
                        replacements.append(f"[{format}: Invalid]")

            for old, new in zip(brackets, replacements):
                tooltip = tooltip.replace(old, new)

            if replacements:
                fp.setDocumentationOfProperty(prop, tooltip)


    def onChanged(self, fp, prop):
        if getattr(self, "updating", False): #ignore signals caused by our own updates
            return

        if fp.Document.Restoring:
            return

        #create/update the dictionary if the quantity property changes
        if fp.getTypeIdOfProperty(prop) == "App::PropertyQuantity":
            self.createQuantityString(fp, prop)

        #update the quantity property if the dictionary string property is changed
        if prop == "DynamicDataQuantityData":
            self.loadQuantityDictionary(fp)
            self.setPropertiesFromDictionary(fp)

    def setPropertiesFromDictionary(self, fp):
        """quantity_dictionary already updated when this is called"""
        props_to_be_removed = []
        for k,v in self.quantity_dictionary.items():

            if k == "Version":
                self.dictionary_version = v
                continue

            if not hasattr(fp, k):
                #user might have deleted that property or renamed it
                props_to_be_removed.append(k)
                continue

            if fp.getTypeIdOfProperty(k) != "App::PropertyQuantity":
                props_to_be_removed.append(k)
                continue

            try:
                quantity = FreeCAD.Units.Quantity(v)

                self.updating = True
                try:
                    setattr(fp, k, quantity.Unit)
                    setattr(fp, k, v)
                finally:
                    self.updating = False

            except Exception as exc:
                FreeCAD.Console.PrintCritical(f"DynamicData: Could not restore App::PropertyQuantity {k} in {fp.Document} during document restore: {exc}")

        for p in props_to_be_removed:
            del self.quantity_dictionary[p]

        if props_to_be_removed:
            self.updating = True
            try:
                fp.DynamicDataQuantityData = json.dumps(self.quantity_dictionary)
            finally:
                self.updating = False

    def loadQuantityDictionary(self, fp):
        """Update the dictionary from the JSON data."""

        self.quantity_dictionary = {}

        if hasattr(fp, "DynamicDataQuantityData"):
            try:
                data = json.loads(fp.DynamicDataQuantityData)

                if not isinstance(data, dict):
                    raise ValueError("DynamicData: loadQuantityDictionary() -> Expected a JSON dictionary")

                if not all(
                    isinstance(k, str) and bool(isinstance(v, str) or isinstance(v, float))
                    for k, v in data.items()
                ):
                    raise ValueError("DynamicData:loadQuantityDictionary(): Invalid Quantity data entries")

                self.quantity_dictionary = data

            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                FreeCAD.Console.PrintCritical(
                    f"DynamicData: Invalid Quantity serialization data: {fp.DynamicDataQuantityData} -> {exc}\n"
                )

    def onDocumentRestored(self, fp):
        """callback for when the document is reloaded, so we can fix the bug in FreeCAD
        where Quantity properties with non-float units always get restored to float types
        strategy: store the data as json in a special string property called DynamicDataQuantityData
        dictionary will contain key/value pairs in form of propertyName / string representation
        example: "MyQuantityProperty":"5 km / h"

        """

        self.updating = False
        self.loadQuantityDictionary(fp)
        self.setPropertiesFromDictionary(fp)


    def execute(self, fp):
        self.updateTooltips(fp)


# if __name__ == "__main__":
#     doc = FreeCAD.ActiveDocument if FreeCAD.ActiveDocument else FreeCAD.newDocument()
#     obj = doc.addObject("App::FeaturePython", "Container")
#     Container(obj)
#     obj.Proxy.__module__ = "Container"
#     obj.ViewObject.Proxy = 0
#     doc.recompute()

#Container view provider class
from pivy import coin
class ContainerVP:

    def __init__(self, obj):
        '''Set this object to the proxy object of the actual view provider'''
        obj.Proxy = self

    def doubleClicked(self,vobj):
        pass

    def attach(self,vobj):
        self.Object = vobj.Object
        self.standard = coin.SoGroup()
        vobj.addDisplayMode(self.standard,"Standard")

    def onDelete(self, vobj, subelements):
        return True

    def setupContextMenu(self, vobj, menu):
        pass

    def updateData(self, fp, prop):
        '''If a property of the handled feature has changed we have the chance to handle this here'''
        pass

    def getDisplayModes(self,obj):
        '''Return a list of display modes.'''
        modes=["Standard"]
        return modes

    def claimChildren(self):
        return[]

    def getDefaultDisplayMode(self):
        '''Return the name of the default display mode. It must be defined in getDisplayModes.'''
        return "Standard"

    def setDisplayMode(self, mode):
        '''Map the display mode defined in attach with those defined in getDisplayModes.\
                Since they have the same names nothing needs to be done. This method is optional'''
        return mode

    def onChanged(self, vp, prop):
        '''Here we can do something when a single property got changed'''
        #FreeCAD.Console.PrintMessage("Change property: " + str(prop) + "\n")
        pass

    def getIcon(self):
        '''Return the icon in XPM format which will appear in the tree view. This method is\
                optional and if not defined a default icon is shown.'''
        iconNormal = """
/* XPM */
static const char *_c9f684adfc8d9af574971aa3d42f904b2c1dba77755bfb774bc748efcf4ae78[] = {
/* columns rows colors chars-per-pixel */
"64 64 113 2 ",
"   c black",
".  c #180000",
"X  c #1D0000",
"o  c #151500",
"O  c #1F1F00",
"+  c #000015",
"@  c #000018",
"#  c #00001D",
"$  c #001818",
"%  c #001F1F",
"&  c #270000",
"*  c #2B0000",
"=  c #2F0000",
"-  c #390000",
";  c #391D00",
":  c #3D1F00",
">  c #2B2B00",
",  c #39391D",
"<  c #3D3D1F",
"1  c #00002B",
"2  c #00182F",
"3  c #18182F",
"4  c #000039",
"5  c #1D1D39",
"6  c #1F1F3D",
"7  c #550000",
"8  c #561D00",
"9  c #5F2F18",
"0  c #733900",
"q  c #552B2B",
"w  c #6A4015",
"e  c #764718",
"r  c #735639",
"t  c #7B5C3D",
"y  c #000055",
"u  c #002B55",
"i  c #002F5F",
"p  c #182F5F",
"a  c #2B2B55",
"s  c #003973",
"d  c #2F4747",
"f  c #2F475F",
"g  c #2A556A",
"h  c #47475F",
"j  c #737356",
"k  c #76765F",
"l  c #7F6A6A",
"z  c gray50",
"x  c #802B00",
"c  c #8F561D",
"v  c #AA5500",
"b  c #80552B",
"n  c #8E5F2F",
"m  c #AA552B",
"M  c #AC7339",
"N  c #8E7647",
"B  c #8F7356",
"V  c #8E765F",
"C  c #997B5C",
"Z  c #D4802B",
"A  c #8E8E5F",
"S  c #AA8055",
"D  c #AC8F56",
"F  c #8E8E76",
"G  c #919179",
"H  c #AC8F73",
"J  c #ACAC73",
"K  c #D4AA55",
"L  c #FDA954",
"P  c #EBC476",
"I  c #1D568F",
"U  c #39738F",
"Y  c #0055AA",
"T  c #2B55AA",
"R  c #3973AC",
"E  c #5F768E",
"W  c #76768E",
"Q  c #558080",
"!  c #738F8F",
"~  c #768E8E",
"^  c #5580AA",
"/  c #568FAC",
"(  c #73ACAC",
")  c #2B80D4",
"_  c #55AAD4",
"`  c #55AAFF",
"'  c #8E8E8E",
"]  c #909090",
"[  c #AAAA80",
"{  c #ACAC8F",
"}  c #B8B899",
"|  c #8080AA",
" . c #ACACAC",
".. c #B7B7B7",
"X. c gray72",
"o. c #FFD480",
"O. c #EBC49D",
"+. c #D4D4AA",
"@. c #FFD4AA",
"#. c #FFFFAA",
"$. c #80AAD4",
"%. c #AAD4D4",
"&. c #80D4FF",
"*. c #AAD4FF",
"=. c #AAFFFF",
"-. c #C6C6C6",
";. c #C8C8C8",
":. c #FFD4D4",
">. c #FFFFD4",
",. c #D4D4FF",
"<. c #D4FFFF",
"1. c gray92",
"2. c white",
/* pixels */
"2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.",
"2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.",
"2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.",
"2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.",
"2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.z z z ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' z z z 2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.",
"2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.z z z ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' z z z 2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.",
"2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.z z z ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' z z z 2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.",
"2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.z z z ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' ' z z z 2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.",
"2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.' ' '  . . . . . . . . . . . . . . . . . . . . . .' ' ' ] ] ] ] ] ] ] ' ' ' ' ;.;.;.2.2.2.2.",
"2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.' ' '  . . . . . . . . . . . . . . . . . . . . . .' ' ' ] ] ] ] ] ] ] ' ' ' ' ;.;.;.2.2.2.2.",
"2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.' ' '  . . . . . . . . . . . . . . . . . . . . . .' ' ' ] ] ] ] ] ] ] ' ' ' ' ;.;.;.2.2.2.2.",
"2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.' ' '  . . . . . . . . . . . . . . . . . . . . . .' ' ' ] ] ] ] ] ] ] ' ' ' ' ;.;.;.2.2.2.2.",
"2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.' ' '  . . . . . . . . . . . . . . . . . . . . . .' ' ' ......................1.1.1.2.2.2.2.",
"2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.' ' '  . . . . . . . . . . . . . . . . . . . . . .' ' ' ......................1.1.1.2.2.2.2.",
"2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.' ' '  . . . . . . . . . . . . . . . . . . . . . .' ' ' ......................1.1.1.2.2.2.2.",
"2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.' ' '  . . . . . . . . . . . . . . . . . . . . . .' ' ' ......................1.1.1.2.2.2.2.",
"2.2.2.2.;.;.;.' ' ' ' ] ] ] ] ] ] ] ' ' '  . . . . . . . . . . . . . . . . . . . . . .' ' ' 2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.",
"2.2.2.2.;.;.;.' ' ' ' ] ] ] ] ] ] ] ' ' '  . . . . . . . . . . . . . . . . . . . . . .' ' ' 2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.",
"2.2.2.2.;.;.;.' ' ' ' ] ] ] ] ] ] ] ' ' '  . . . . . . . . . . . . . . . . . . . . . .' ' ' 2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.",
"2.2.2.2.;.;.;.' ' ' ' ] ] ] ] ] ] ] ' ' '  . . . . . . . . . . . . . . . . . . . . . .' ' ' 2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.",
"2.2.2.2.1.1.1.......................' ' '  . . . . . . . . . . . . . . . . . . . . . .' ' ' 2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.",
"2.2.2.2.1.1.1.......................' ' '  . . . . . . . . . . . . . . . . . . . . . .' ' ' 2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.",
"2.2.2.2.1.1.1.......................                s  . . . . . . . . . . . . . . . .' ' ' G 9               Y 2.2.2.2.2.2.2.2.",
"2.2.2.2.1.1.1.....................L 9               s  . . . . . . . . . . . . . . . .' ' ' L                 Y 2.2.2.2.2.2.2.2.",
"2.2.2.2.1.1.1.....................L                 s  . . . . . . . . . . . . . . . .' ' ' L                 Y 2.2.2.2.2.2.2.2.",
"2.2.2.2.1.1.1.....................L                 s  . . . . . . . . . . . . . . . .' ' ' L 9               Y 2.2.2.2.2.2.2.2.",
"2.2.2.2.1.1.1.......................9               s  . . . . . . . . . . . . . . . .' ' ' '                 Y 2.2.2.2.2.2.2.2.",
"2.2.2.2.1.1.1.......................' ' ' D X       s  . . . . . . . . . . . . . . . .' ' ' ' ' ' ' o.X       Y 2.2.2.2.2.2.2.2.",
"2.2.2.2.-.-.-.' ] ] ] ] ] ] ] ] ] ] ' ' ' D X       s  . . . . . . . . . . . . . . . .' ' ' ] ' ' ' o.X       Y 2.2.2.2.2.2.2.2.",
"2.2.2.2.-.-.-.' ] ] ] ] ] ] ] ] ] ] ' ' ' D X       s  . . . . . . . . . . . . . . . .' ' ' ] ' ' ' o.X       Y 2.2.2.2.2.2.2.2.",
"2.2.2.2.-.-.-.' ] ] ] ] ] ] ] ] ] ] ' ' ' D X       s  . . . . . . . . . . . . . . . .' ' ' ] ' ' ' o.X       Y 2.2.2.2.2.2.2.2.",
"2.2.2.2.-.-.-.' ] ] ] ] ] ] ] ] ] ] ' ' ' D X       s  . . . . . . . . . . . . . . . .' ' ' 2.2.2.2.o.        Y 2.2.2.2.2.2.2.2.",
"2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.' ' ' D         s  . . . . . . . . . . . . . . . .' ' ' 2.2.2.2.o.        Y 2.2.2.2.2.2.2.2.",
"2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.' ' ' D         s  . . . . . . . . . . . . . . . .' ' ' 2.2.2.2.o.        Y 2.2.2.2.2.2.2.2.",
"2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.' ' ' D         s  . . . . . . . . . . . . . . . .' ' ' >.2.2.2.o.        Y 2.2.2.2.2.2.2.2.",
"2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.' ' ' D X       s  . . . . . . . . . . . . . . . .' ' ' 2.2.2.2.o.*       Y 2.2.2.2.2.2.2.2.",
"2.2.2.2.-.-.-.' ' ' ' ] ' ' ' ' ] ] ' ' ' D X       s  . . . . . . . . . . . . . . . .' ' ' 2.2.2.2.o.*       Y 2.2.2.2.2.2.2.2.",
"2.2.2.2.-.-.-.' ' ' ' ] ' ' ' ' ] ] ' ' ' D X       s  . . . . . . . . . . . . . . . .' ' ' 2.2.2.2.o.*       Y 2.2.2.2.2.2.2.2.",
"2.2.2.2.-.-.-.' ' ' ' ] ] ] ' ' ] ] ' ' ' D X       s  . . . . . . . . . . . . . . . .' ' ' 2.2.2.2.o.*       Y 2.2.2.2.2.2.2.2.",
"2.2.2.2.-.-.-.' ' ' ' ] ] ] ] ' ] ] ' ' ' D X       s  . . . . . . . . . . . . . . . .' ' ' 2.2.2.2.o.*       Y 2.2.2.2.2.2.2.2.",
"2.2.2.2.1.1.1.X.X.X.C < O       % 6 h ~ ' D X       s  . . . . . . . . . . . .B , O       $ a | <.2.o.*       Y 2.2.2.2.2.2.2.2.",
"2.2.2.2.1.1.1.} t X                     3 j X       s  . . . . . . . . .{ r X                     a [ *       Y 2.2.2.2.2.2.2.2.",
"2.2.2.2.1.1.O.:                                     s  . . . . . . . .H ;                                     Y 2.2.2.2.2.2.2.2.",
"2.2.2.2.1.P &                                       s  . . . . . . .D X                                       Y 2.2.2.2.2.2.2.2.",
"2.2.2.2.#.7           a %.2.2.2.+.b                 s  . . . . . .J -           5 !  .' ' k b                 Y 2.2.2.2.2.2.2.2.",
"2.2.2.2.v         1 _ 2.2.2.2.2.2.2.V =             s  . . . . . .0         # U  . . .' ' ' 2.@.7             Y 2.2.2.2.2.2.2.2.",
"2.2.2.L         1 &.2.2.2.2.2.2.2.2.' A =           s  . . . . .M         # /  . . . .' ' ' 2.2.#.7           Y 2.2.2.2.2.2.2.2.",
"2.2.2.v         ) 2.2.2.2.2.2.2.2.2.' ' n           s  . . . . .0         I  . . . . .' ' ' 2.2.2.L           Y 2.2.2.2.2.2.2.2.",
"2.2.#.7       y =.2.2.2.2.2.2.2.2.2.' ' F 8         s  . . . .J -       4 (  . . . . .' ' ' 2.2.2.>.x         Y 2.2.2.2.2.2.2.2.",
"2.2.L         Y 2.2.2.2.2.2.2.2.2.2.' ' ' c         s  . . . .M         s  . . . . . .' ' ' 2.2.2.2.Z         Y 2.2.2.2.2.2.2.2.",
"2.2.L         ) 2.2.2.2.2.2.2.2.2.2.' ' ' M         s  . . . .M         I  . . . . . .' ' ' 2.2.2.2.L         Y 2.2.2.2.2.2.2.2.",
"2.2.L         ` 2.2.2.2.2.2.2.2.2.2.' ' ' D X       s  . . . .M         R  . . . . . .' ' ' 2.2.2.2.o.*       Y 2.2.2.2.2.2.2.2.",
"2.2.L         ) 2.2.2.2.2.2.2.2.2.2.' ' ' M         s  . . . .M         I  . . . . . .' ' ' 2.2.2.2.L         Y 2.2.2.2.2.2.2.2.",
"2.2.o.*       Y 2.2.2.2.2.2.2.2.2.2.' ' ' c         s  . . . .D X       s  . . . . . .' ' ' 2.2.2.2.Z         Y 2.2.2.2.2.2.2.2.",
"2.2.#.7       y =.2.2.2.2.2.2.2.2.2.' ' F 8         s  . . . .J -       4 (  . . . . .' ' ' 2.2.2.>.x         Y 2.2.2.2.2.2.2.2.",
"2.2.2.v         Y 2.2.2.2.2.2.2.2.2.' ' e           s  . . . . .0         s  . . . . .' ' ' 2.2.2.Z           Y 2.2.2.2.2.2.2.2.",
"2.2.2.o.*         T <.2.2.2.2.2.2.2.z w             i ' ' ' ' ' N .         p ~ ' ' ' z z z 2.2.Z             Y 2.2.2.2.2.2.2.2.",
"2.2.2.2.Z           1 ^ ,.2.2.2.:.K o                     2 E ' ' e           @ f W ' z z l K >                     u *.2.2.2.2.",
"2.2.2.2.2.m                               d .               i ' ' ' 9                               Q *               Y 2.2.2.2.",
"2.2.2.2.2.2.Z                         + g N .               i ' ' ' ' e                         1 _ o.*               Y 2.2.2.2.",
"2.2.2.2.2.2.2.@.q                   u &.2.o.*             u *.2.2.2.2.2.@.q                   u &.2.o.*             u *.2.2.2.2.",
"2.2.2.2.2.2.2.2.2.:.S q *       a $.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.:.S q *       a $.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.",
"2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.",
"2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2.2."
};"""

        return iconNormal

    def __getstate__(self):
        '''When saving the document this object gets stored using Python's json module.\
                Since we have some un-serializable parts here -- the Coin stuff -- we must define this method\
                to return a tuple of all serializable objects or None.'''
        return None

    def __setstate__(self,state):
        '''When restoring the serialized object from document we have the chance to set some internals here.\
                Since no data were serialized nothing needs to be done here.'''
        return None



####################################################################################
# dialog for adding new property

class EvalError(Exception):
    def __init__(self, message="Evaluation error occurred"):
        self.message = message
        super().__init__(self.message)

class MultiTextInput(QtGui.QDialog):
    def __init__(self, obj, cmd):
        QtGui.QDialog.__init__(self)
        self.obj = obj
        self.cmd = cmd #cmd is the command class
        layout = QtGui.QGridLayout()
        #layout.setColumnStretch(1, 1)
        self.addAnotherProp = False
        self.label = QtGui.QLabel(self)
        self.objLabelPrefix = QtGui.QLabel("Target object:")
        self.objLabel = QtGui.QLabel("")
        self.objIcon = QtGui.QLabel()
        obj_label = self.obj.Label
        if self.obj.Name != obj_label:
            obj_label = f"{self.obj.Label} ({self.obj.Name})"
        self.objLabel.setText(obj_label)
        self.objIcon.setPixmap(self.obj.ViewObject.Icon.pixmap(32,32))
        self.label.setText("In Value field:\nUse =expr for expressions, e.g. =Box.Height\n")
        self.propertyTypeLabel = QtGui.QLabel("Select App::Property type:")
        self.listWidget = QtGui.QListWidget()
        self.listWidget.currentItemChanged.connect(self.onListWidgetCurrentItemChanged)
        self.label2 = QtGui.QLabel("")
        self.label2.setStyleSheet("color: red;")
        self.label3 = QtGui.QLabel("")
        self.label3.setStyleSheet("color: red;")
        self.label4 = QtGui.QLabel("")
        self.nameLabel = QtGui.QLabel("Name: ")
        self.nameEdit = QtGui.QLineEdit(self)
        self.nameEdit.textChanged.connect(self.on_text_changed)
        self.valueLabel = QtGui.QLabel("Value: ")
        self.valueEdit = QtGui.QLineEdit(self)
        self.valueEdit.textChanged.connect(self.on_value_changed)
        self.groupLabel = QtGui.QLabel("Group: ")
        self.groupCombo = QtGui.QComboBox(self)
        self.groupCombo.setEditable(True)
        self.tooltipLabel = QtGui.QLabel("Tooltip: ")
        self.tooltipPrependLabel = QtGui.QLabel("")
        self.tooltipEdit = QtGui.QPlainTextEdit(self)

        layout.addWidget(self.label, 0, 0, 2, 5)
        layout.addWidget(self.objLabelPrefix, 2, 0, 1, 1)
        layout.addWidget(self.objLabel, 2, 2, 1, 2)
        layout.addWidget(self.objIcon, 2, 1, 1, 1)
        layout.addWidget(self.propertyTypeLabel, 3, 0, 1, 6)
        layout.addWidget(self.listWidget, 4, 0, 1, 6)
        layout.addWidget(self.nameLabel, 5, 0, 1, 1)
        layout.addWidget(self.nameEdit, 5, 1, 1, 5)
        layout.addWidget(self.label4, 6, 1, 1, 5)
        layout.addWidget(self.valueLabel, 7, 0, 1, 1)
        layout.addWidget(self.valueEdit, 7, 1, 1, 5)
        layout.addWidget(self.groupLabel, 8, 0, 1, 1)
        layout.addWidget(self.groupCombo, 8, 1 , 1, 5)
        layout.addWidget(self.tooltipLabel, 9, 0, 1, 1)
        layout.addWidget(self.tooltipPrependLabel, 9, 1, 1, 1)
        layout.addWidget(self.tooltipEdit, 9, 2, 1, 4)
        layout.addWidget(self.label2, 10, 0, 1, 5)
        layout.addWidget(self.label3, 11, 0, 1, 5)
        self.buttons = QtGui.QDialogButtonBox(
            QtGui.QDialogButtonBox.Ok.__or__(QtGui.QDialogButtonBox.Cancel),
            QtCore.Qt.Horizontal, self)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.buttons.setCenterButtons(True)
        addAnother = QtGui.QPushButton("Apply", self)
        self.buttons.addButton(addAnother, QtGui.QDialogButtonBox.ActionRole)
        addAnother.clicked.connect(self.addAnotherProperty)
        layout.addWidget(self.buttons, 12, 0, 1, 5)
        self.setLayout(layout)

    def addAnotherProperty(self):
        """user has clicked Apply button, so this informs parent command
        class to reopen the dialog after adding property"""
        self.addAnotherProp = True
        self.accept()

    @property
    def Current(self):
        return self.listWidget.currentItem().text()

    def onListWidgetCurrentItemChanged(self,current,previous):
        """when the user selects a different property type, suggest a name for the property"""
        candidate = self.cmd.getNewPropertyNameCandidate(self.obj, current.text())
        self.nameEdit.setText(candidate)
        self.tooltipPrependLabel.setText(f"[{current.text()}]")
        defaults = {
            "Angle": "32 deg or pi rad or 45",
            "Color": "(255,0,0) or red or #ff0000",
            "Direction": "create(<<vector>>; 0; 0; 0)",
            "Enumeration": """["small";"medium";"large"]""",
            "File": "c:/users/username/Documents/freecad/macros",
            "FloatConstraint": "(0;-360;360;15) = (initial, min, max, step)",
            "FloatList": "(1;2;3)",
            "Font": "Arial",
            "Length": "6' + 2\" or 5m or 17",
            "Vector": "create(<<vector>>; 0; 0; 0)",
            "VectorDistance": "create(<<vector>>; 0; 0; 0)",
            "VectorList": "((1;2;3);(4;5;6))",
            "IntegerConstraint": "(0;-360;360;45) = (initial, min, max, step)",
            "IntegerList": "(1;2;3;4)",
            "Link": "ObjectNameOrLabel",
            "LinkChild": "ObjectNameOrLabel",
            "LinkGlobal": "ObjectNameOrLabel",
            #"LinkSubList": "[(Object1NameOrLabel,(Face1,Edge2)),(Object2NameOrLabel,(Vertex1))]",
            "LinkSubList": "[(Extrude,(Face1,Edge2)),(Sketch,(Vertex1))]",
            "PlacementLink": "ObjectNameOrLabel",
            "PlacementList": "(will not appear in data tab) list(create(<<placement>>;"
                        "create(<<vector>>; 0; 0; 0); create(<<rotation>>; 0; 0; 0)))",
            "Position": "create(<<vector>>;10;20;30)",
            "Matrix": "((1;0;0;0),(0;1;0;0),(0;0;1;0),(0;0;0;1))",
            "Quantity": "1 km/h or 9.81 m/s^2 or 1 psi or 360/5 deg",
            "QuantityConstraint": "Not well supported as of v27.1.0, suggest use Quantity",
            "Path": "c:/users/username/documents",
            "LinkList": "[Obj1,Obj2,Obj3]",
            "Placement": "create(<<placement>>; create(<<vector>>;10;20;30); create(<<rotation>>; create(<<vector>>;1;0;0);45))",
            "Rotation": "create(<<rotation>>; create(<<vector>>;1;0;0);45)",
            "String": "Your string here",
            "StringList": "[a;b;c]",
            "Temperature": "0.00 K",
            "Precision": "1e-7",

        }
        if current.text() in defaults.keys():
            self.valueEdit.setPlaceholderText(defaults[current.text()])
        else:
            self.valueEdit.setPlaceholderText("")
        self.on_value_changed()

    def on_value_changed(self):
        """this just provides a pre-evaluation of the value and displays in a label"""
        val = self.valueEdit.text()
        skiplist = ["StringList","Font"]
        if self.Current in skiplist:
            self.label4.setText("")
            return
        elif self.Current == "Temperature":
            if "C" in val or "F" in val:
                self.label4.setStyleSheet("color:red;")
                self.label4.setText("Note: F and C units not supported.")
            else:
                self.label4.setText(val)
                self.label4.setStyleSheet("color:black;")
            return

        elif self.Current in [
            "LinkSubList",
            "LinkSubListChild",
            "LinkSubListGlobal",
            "LinkSubListHidden",
            "XLinkSubList",
            "XLinkSubListChild",
            "XLinkSubListGlobal",
            "XLinkSubListHidden"
        ]:
            try:
                txt = self.cmd.getLinkSubList(val, self.obj.Document, "X" in self.Current)
                self.label4.setText(f"{txt}")
                self.label4.setStyleSheet("color:black;")
            except EvalError as ev:
                self.label4.setText(ev.message)
                self.label4.setStyleSheet("color:red;")
            return
        elif self.Current in ["XLinkList",
                              "LinkList",
                              "LinkListGlobal",
                              "LinkListChild"]:
            try:
                txt = self.cmd.getLinkList(val, self.obj.Document, "X" in self.Current)
                self.label4.setText(f"{txt}")
                self.label4.setStyleSheet("color:black;")
            except EvalError as ev:
                self.label4.setText(ev.message)
                self.label4.setStyleSheet("color:red;")
            return
        elif self.Current in ["XLink",
                              "Link",
                              "LinkChild",
                              "LinkGlobal",
                              "PlacementLink"]:
            txt = self.cmd.getLink(val, self.obj.Document, "X" in self.Current)
            self.label4.setText(f"{txt}")
            self.label4.setStyleSheet("color:black;")
            return
        elif self.Current == "Color":
            if not val:
                self.label4.setText("")
                return
            clr = self.cmd.getColor(val)
            if clr:
                self.label4.setText(f"{clr}")
                clr2 = tuple(255-c for c in clr)
                self.label4.setStyleSheet(f"color: rgb{clr2};background-color: rgb{clr};")
            else:
                self.label4.setText("Invalid color")
                self.label4.setStyleSheet("color:red;")
            return
        result = "invalid"
        if not val:
            self.label4.setText("")
            return
        if val.startswith("="):
            val = val[1:]
        try:
            result = f"{self.cmd.eval_expr(val)}"
            self.label4.setStyleSheet('color: black')
            self.label4.setText(str(result))
        except EvalError as ev:
            self.label4.setStyleSheet('color: red')
            self.label4.setText(ev.message)


    def on_text_changed(self):
        """handler for the property name field when it changes"""
        name = self.nameEdit.text()
        if ";" in name:
            name = name[:name.index(";")]
        #label2 is for invalid name messages
        #later label3 shows where there is a conflict with an existing name
        if not self.cmd.isValidName(self.obj, name):
            if name:
                self.label2.setText(f"{name} is not a valid name, suggestion: {self.cmd.fixName(self.obj, name)}")
            else:
                self.label2.setText("Name field cannot be empty.")
        else:
            self.label2.setText("")

        self.on_edit_finished()

    def on_edit_finished(self):
        """we still support the original semicolon-delimited way of adding properties
        in a single QLineEdit even though that was very user-unfriendly"""
        if ";" in self.nameEdit.text():
            hasValue = False
            propertyName = self.nameEdit.text()
            split = propertyName.split(';')
            propertyName = split[0].replace(' ','_')
            if len(propertyName) == 0:
                propertyName = "Prop"
            if len(split)>1: #has a group name
                if len(split[1])>0: #allow for ;; empty string to mean use current group name
                    self.groupCombo.setCurrentText(split[1])
            if len(split)>2: #has a tooltip
                if len(split[2])>0:
                    self.tooltipEdit.setText(split[2])
            if len(split)==4: #has a value
                hasValue = True
                val = split[3]
            self.groupCombo.setEnabled(False)
            if hasValue:
                self.valueEdit.setText(val)
            self.valueEdit.setEnabled(False)
            self.tooltipEdit.setEnabled(False)
        else:
            self.groupCombo.setEnabled(True)
            self.valueEdit.setEnabled(True)
            self.tooltipEdit.setEnabled(True)
            propertyName = self.nameEdit.text()
        if hasattr(self.obj,propertyName):
            self.label3.setText(f"Property name already exists, suggestion: {self.cmd.getNewPropertyNameCandidate(self.obj, propertyName)}")
        else:
            self.label3.setText('')


######################################################################################
# Add a dynamic property to the object


class DynamicDataAddPropertyCommandClass(DynamicDataBaseCommandClass):
    """Add Property Command"""
    global mostRecentTypes
    global mostRecentTypesLength

    def __init__(self):
        #global mostRecentTypes
        global mostRecentTypesLength
        import locale
        import operator as op
        self.obj = None #set in IsActive()
        self.groupName = "DefaultGroup"
        self.defaultPropertyName = "Prop"
        self.tooltip = "tip"
        self.value = 0

        pg = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/DynamicData")
        mostRecentTypesLength = pg.GetInt('mruLength',5)
        for ii in range(0, mostRecentTypesLength):
            mostRecentTypes.append(pg.GetString('mru'+str(ii),""))

    def GetResources(self):
        return {'Pixmap'  : os.path.join( iconPath , 'AddProperty.svg'),
                'MenuText': "&Add Property",
                'Accel'   : "Ctrl+Shift+D,A",
                'ToolTip' : "Add a custom property to the DynamicData object"}

    def Activated(self):
        global mostRecentTypes
        global mostRecentTypesLength

        doc = FreeCAD.ActiveDocument
        obj = self.obj
        items = self.PropertyTypes
        recent = []
        pg = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/DynamicData")
        mostRecentTypesLength = pg.GetInt('mruLength',5)
        for ii in range(mostRecentTypesLength-1,-1,-1):
            if mostRecentTypes[ii]:
                recent.insert(0,mostRecentTypes[ii])
                pg.SetString('mru'+str(ii), mostRecentTypes[ii])

        #create and initialize dialog
        dlg = MultiTextInput(obj, self)
        dlg.setWindowFlags(windowFlags)
        dlg.setWindowTitle("DynamicData Add Property")
        icon = QtGui.QIcon(self.GetResources()["Pixmap"])
        dlg.setWindowIcon(icon)
        items = recent+items
        dlg.listWidget.addItems(items)
        dlg.listWidget.setCurrentRow(0)
        item = items[0]
        candidate = self.getNewPropertyNameCandidate(self.obj, item)
        dlg.nameEdit.setText(candidate)
        dlg.nameEdit.selectAll()

        #props = obj.PropertiesList
        groups = self.getGroups(self.obj)
        dlg.groupCombo.addItems(groups)
        dlg.tooltipLabel.setText("Tooltip:")
        dlg.tooltipPrependLabel.setText("["+item+"]")

        #execute dialog
        ok = dlg.exec_()
        if not ok:
            return
        item = dlg.listWidget.currentItem().text()
        if not item in mostRecentTypes:
            mostRecentTypes.insert(0,item)
        else:
            mostRecentTypes.remove(item) #ensure it is at front of the list
            mostRecentTypes.insert(0,item)
        if len(mostRecentTypes)>mostRecentTypesLength:
            mostRecentTypes = mostRecentTypes[:mostRecentTypesLength]
        for ii in range(mostRecentTypesLength-1,-1,-1):
            if mostRecentTypes[ii]:
                pg.SetString('mru'+str(ii), mostRecentTypes[ii])
        propName = dlg.nameEdit.text()
        self.propertyName = propName if not ";" in propName else propName[:propName.index(";")]
        self.groupName = dlg.groupCombo.currentText()
        self.tooltip = dlg.tooltipEdit.toPlainText()
        try:
            self.value = self.eval_expr(dlg.valueEdit.text())
        except EvalError as ev:
            self.value = dlg.valueEdit.text()

        doc.openTransaction("DynamicData: Add Property")
        self.obj.addProperty(f"App::Property{item}", self.propertyName, self.groupName, self.tooltip)
        doc.commitTransaction()
        doc.openTransaction("DynamicData: Set property value")
        if "Link" in item:
            link_value = self.processLinkTypes(item, doc, self.value)
            if link_value:
                setattr(self.obj, self.propertyName, link_value)
        elif item == "StringList" and self.value:
            val = self.value[1:-1] #strip the [] brackets
            vals = val.split(",") if "," in val else val.split(";") if ";" in val \
                                        else ast.literal_eval(self.value)
            setattr(self.obj, self.propertyName, vals)

        elif item == "Quantity":
            quantity = App.Units.Quantity(self.value) if self.value != "" \
                    else App.Units.Quantity(0)
            unit = quantity.Unit
            setattr(self.obj, self.propertyName, unit)
            setattr(self.obj, self.propertyName, self.value)
            if not self.isDDObject(self.obj):
                FreeCAD.Console.PrintUserWarning(
                    "Quantity types should only go in dd objects if you wish "
                    "to use custom units other than unitless float."
                )
            else: #is a dd object, check if we need to add the Container proxy
                # is it already installed?
                if obj.Proxy is None:
                    answer = QtWidgets.QMessageBox.question(
                        FreeCADGui.getMainWindow(),
                        "Enable Quantity Support",
                        "Enable the DynamicData Container class for this dd object?\n\n"
                        "This enables persistence and restoration of custom "
                        "PropertyQuantity units, a workaround for a bug in FreeCAD. "
                        "But when sharing files with "
                        "users who do not have DynamicData installed they might "
                        "see error messages when loading files containing dd objects "
                        "Note also, if the workbench is not installed "
                        "the users receiving the file will not be able to make use "
                        "of this feature.  On their machines the property will be a "
                        "unitless float.\n\n"
                        "A separate property named DynamicDataQuantityData name will "
                        "be created if it doesn't already exist.  You can edit that "
                        "string property to "
                        "edit the Quantity property's unit and/or value, for example "
                        "you could change 5 km to 3m / s.  If you do this without "
                        "adding support with the Container class when opening the file "
                        "with the property that formerly was 25 m^2 will now be a unitless "
                        "float with value 25.0."
                        ,
                        QtWidgets.QMessageBox.StandardButton.Yes |
                        QtWidgets.QMessageBox.StandardButton.No,
                        QtWidgets.QMessageBox.StandardButton.Yes
                    )

                    if answer == QtWidgets.QMessageBox.StandardButton.Yes:
                        self.toggleContainerClass(self.obj, True)
                        self.obj.Proxy.createQuantityString(self.obj, self.propertyName)

        elif isinstance(self.value, str):
            if self.value.startswith("="):
                self.obj.setExpression(self.propertyName, self.value[1:])
            elif self.value:
                setattr(self.obj, self.propertyName, self.value)

        elif self.value:
            try:
                setattr(self.obj, self.propertyName, self.value)
            except:
                setattr(self.obj, self.propertyName, f"{self.value}")
        doc.commitTransaction()
        doc.recompute()
        self.checkAddAnother(dlg)
        dlg.deleteLater()
        return

    def getColor(self, userstring):
        """user might enter 'red' or 'green' or (255,255,255)
           all should be returned in form of (255,255,255)"""
        # Try to match the input with a tuple
        tuple_match = re.match(r'\((\d+),(\d+),(\d+)\)', userstring.replace(";",","))
        if tuple_match:
            return tuple(map(int, tuple_match.groups()))

        # Check if the input matches a color name
        color = QtGui.QColor(userstring.replace(";",","))
        if color.isValid():
            return color.red(), color.green(), color.blue()

        # Try to match the input as a hexadecimal value
        hex_match = re.match(r'#([0-9a-fA-F]{6})', userstring.replace(";",","))
        if hex_match:
            hex_value = hex_match.group(1)
            return tuple(int(hex_value[i:i+2], 16) for i in (0, 2, 4))

        # If none of the patterns match, return None or handle the case accordingly
        return None


    def eval_expr(self, expr):
        if not expr:
            return ""
        try:
            retval = self.obj.evalExpression(expr)
            return retval
        except:
            try:
                retval = ast.literal_eval(expr)
                return retval
            except:
                try:
                    retval = ast.literal_eval(expr.replace(";",","))
                    return retval
                except:
                    raise EvalError(f"Cannot evaluate {expr}\n")

    def checkAddAnother(self,dlg):
        modifiers = QtGui.QApplication.keyboardModifiers()
        if modifiers == QtCore.Qt.ControlModifier or dlg.addAnotherProp: #Ctrl+OK or Apply
            dlg.deleteLater()
            self.Activated()

    def IsActive(self):
        if not FreeCAD.ActiveDocument:
            return False
        selection = Gui.Selection.getSelection()
        if len(selection) == 1:
            self.obj = selection[0]
            return True
        #in case nothing is selected we can use the dd object, but only if there is only 1 dd object
        objs = [obj for obj in FreeCAD.ActiveDocument.Objects if hasattr(obj, "DynamicData")]
        if len(objs) == 1:
            self.obj = objs[0]
            return True
        return False



#Gui.addCommand("DynamicDataAddProperty", DynamicDataAddPropertyCommandClass())

########################################################################################
# Rename group

class DynamicDataMoveToNewGroupCommandClass(DynamicDataBaseCommandClass):
    """Move properties to new group"""

    def GetResources(self):
        return {'Pixmap'  : os.path.join(iconPath , 'MoveToGroup.svg'),
                'MenuText': "Move to new &group",
                'Accel'   : "Ctrl+Shift+D,G",
                'ToolTip' : "Move dynamic properties to new group.\n\
This effectively renames a group if you move all properties.\n\
Only works with dynamic properties"}

    def getPropertiesOfGroup(self,obj,group):
        props = [p for p in obj.PropertiesList if bool(obj.getGroupOfProperty(p) == group or group == "<All groups>") and self.isDynamic(obj,p)]
        return self.getSelectedObjects(props, "Select properties to move to new group", checkAll=True)

    def Activated(self):
        doc = self.obj.Document
        selection = Gui.Selection.getSelection()
        #remove the property
        window = FreeCADGui.getMainWindow()
        items = self.getGroups(self.obj)
        if not items:
            FreeCAD.Console.PrintError(f"DynamicData::Error -- no groups of {self.obj.Label} may be renamed\n")
            return
        if len(items)==0:
            FreeCAD.Console.PrintMessage("DynamicData: no properties.\n")
            return
        items.insert(0,"<All groups>")
        item,ok = QtGui.QInputDialog.getItem(window,'DynamicData','Move properties to new group tool.\n\n\
This can be used to rename a group, by moving all properties to a new group.\n\
Select source group to pick properties from, or all groups to pick from all.\n', items, 0, False, windowFlags)
        if not ok:
            return
        else:
            props = self.getPropertiesOfGroup(self.obj, item)
            if props:
                toGroup = self.getGroups(self.obj,[item])
                items2 = ["<New group>"] + toGroup
                item2,ok = QtGui.QInputDialog.getItem(window,'DynamicData','Move properties to new group tool\n\nSelect destination group\n'\
                            ,items2, 0, False, windowFlags)
                if not ok:
                    return
                if item2 == items2[0]:
                    newName,ok = QtGui.QInputDialog.getText(window, "Group name","Enter a new name for this group:",text="DefaultGroup")
                else:
                    newName = item2
                if not ok:
                    return
                doc.openTransaction("Move to new group")
                for prop in props:
                    try:
                        self.obj.setGroupOfProperty(prop, newName)
                        FreeCAD.Console.PrintMessage(f"Property {prop} move to group {newName}\n")
                    except Exception as ex:
                        FreeCAD.Console.PrintError(f"Cannot move {prop}, only dynamic properties are supported\n")
                doc.commitTransaction()
        #refresh property view
        if self.obj in selection:
            FreeCADGui.Selection.removeSelection(self.obj)
            FreeCADGui.Selection.addSelection(self.obj)
        doc.recompute()
        return

    def IsActive(self):
        if not FreeCAD.ActiveDocument:
            return False
        selection = Gui.Selection.getSelection()
        if len(selection) == 1 and self.getDynamicProperties(selection[0]) and self.getGroups(selection[0]):
            self.obj = selection[0]
            return True
        #where nothing is selected and there is only one dd object, use that object
        if len(selection) == 0:
            dds = [obj for obj in FreeCAD.ActiveDocument.Objects if hasattr(obj,"DynamicData")]
            if len(dds) == 1:
                self.obj = dds[0]
                return True
        return False
########################################################################################
# Rename a custom dynamic property

class DynamicDataRenamePropertyCommandClass(DynamicDataBaseCommandClass):
    """Rename Property Command"""
    def __init__(self):
        self.obj = None

    def GetResources(self):
        return {'Pixmap'  : os.path.join(iconPath , 'RenameProperty.svg'),
                'MenuText': "Re&name Property",
                'Accel'   : "Ctrl+Shift+D,N",
                'ToolTip' : "Rename a dynamic property"}

    def getProperty(self,obj):
        props = self.getDynamicProperties(obj)
        if props:
            items = props
            if len(items) == 1:
                return items[0]
            item, ok = QtGui.QInputDialog.getItem(FreeCADGui.getMainWindow(), "Rename", "Select property to rename:", items, editable=False)
            if not ok:
                return []
            return item
        else:
            FreeCAD.Console.PrintError(f"{obj.Label} has no dynamic properties to rename\n")
            return None

    def getNewPropertyName(self, obj, prop):
        """get from user new name for this property, ensure no conflict"""
        already = [p for p in obj.PropertiesList] #already have these property names
        newName, ok = QtGui.QInputDialog.getText(FreeCADGui.getMainWindow(), "Rename", f"Enter new name for {prop}:", QtGui.QLineEdit.EchoMode.Normal, prop)
        if not ok:
            return ""
        while ok and newName in already:
            newName, ok = QtGui.QInputDialog.getText(FreeCADGui.getMainWindow(), "Rename", f"Property already exists.  Enter new name for {prop}:", QtGui.QLineEdit.EchoMode.Normal, prop)
        return newName if ok else ""

    def getInExprs(self, obj, prop):
        """get the incoming expressions bound to this property
           returns a list of tuples in the form: [(object, propertyname, expression),]
        """
        inExprs = []
        inobjs = [obj] + [o for o in obj.InList]
        for inobj in inobjs:
            for expr in inobj.ExpressionEngine:
                if prop in expr[1]:
                    inExprs.append(tuple([inobj, expr[0], expr[1]]))
        return inExprs

    def Activated(self):
        doc = self.obj.Document
        prop = self.getProperty(self.obj) #string name of property
        if not prop:
            return
        outExpr = self.getOutExpr(self.obj, prop)
        if not outExpr:
            propval = getattr(self.obj, prop)
        newName = self.getNewPropertyName(self.obj, prop)
        if not newName:
            return

        inExprs = self.getInExprs(self.obj, prop)
        typeId = self.obj.getTypeIdOfProperty(prop)

        docu = self.obj.getDocumentationOfProperty(prop)
        group = self.obj.getGroupOfProperty(prop)
        doc.openTransaction(f"Rename {prop}")
        self.obj.addProperty(typeId, newName, group, docu)
        if typeId == "App::PropertyQuantity":
            setattr(self.obj, newName, getattr(self.obj, prop).Unit)
        if outExpr:
            self.obj.setExpression(newName, outExpr)
        else:
            setattr(self.obj, newName, propval)
        for inExpr in inExprs:
            inExpr[0].setExpression(inExpr[1], inExpr[2].replace(prop,newName))
        self.obj.removeProperty(prop)
        doc.commitTransaction()
        if self.obj in FreeCADGui.Selection.getSelection():
            FreeCADGui.Selection.removeSelection(self.obj)
            FreeCADGui.Selection.addSelection(self.obj)
        doc.recompute()
        return

    def IsActive(self):
        if not FreeCAD.ActiveDocument:
            return False
        selection = Gui.Selection.getSelection()
        if len(selection) == 1 and self.getDynamicProperties(selection[0]):
            self.obj = selection[0]
            return True
        #where nothing is selected and there is only one dd object, use that object
        if len(selection) == 0:
            dds = [obj for obj in FreeCAD.ActiveDocument.Objects if hasattr(obj,"DynamicData")]
            if len(dds) == 1:
                self.obj = dds[0]
                return True
        return False

#Gui.addCommand("DynamicDataRenameProperty", DynamicDataRenamePropertyCommandClass())
########################################################################################

# Retype a custom dynamic property

class DynamicDataRetypePropertyCommandClass(DynamicDataBaseCommandClass):
    """Retype Property Command"""
    def __init__(self):
        self.obj = None

    def GetResources(self):
        return {'Pixmap'  : os.path.join(iconPath , 'RetypeProperty.svg'),
                'MenuText': "Ret&ype Property",
                'Accel'   : "Ctrl+Shift+D,Y",
                'ToolTip' : "Retype a dynamic property"}

    def getProperty(self,obj):
        props = self.getDynamicProperties(obj)
        if props:
            items = props
            if len(items) == 1:
                return items[0]
            item, ok = QtGui.QInputDialog.getItem(FreeCADGui.getMainWindow(), "Retype", "Select property to retype:", items, editable=False)
            if not ok:
                return []
            return item
        else:
            FreeCAD.Console.PrintError(f"{obj.Label} has no dynamic properties to retype\n")
            return None

    def getNewPropertyType(self, obj, prop):
        """get from user new type for this property"""

        curType = self.obj.getTypeIdOfProperty(prop)
        newType, ok = QtGui.QInputDialog.getItem(FreeCADGui.getMainWindow(), "Retype",
        f""" <span>
Current type is {curType[13:]}.<br/><br/>
<span style='color: red;'>
THIS CANNOT BE UNDONE!  CANCEL AND SAVE YOUR FILE <br/>
JUST IN CASE IT DOES NOT WORK!<br/>
</span><br/>

Select new type for {prop}:<br/> </span>

""", self.PropertyTypes, editable=False)

        return f"App::Property{newType}" if ok else ""

    def Activated(self):
        doc = self.obj.Document
        prop = self.getProperty(self.obj) #string name of property
        if not prop:
            return
        newType = self.getNewPropertyType(self.obj, prop)
        if not newType:
            return

        docu = self.obj.getDocumentationOfProperty(prop)
        group = self.obj.getGroupOfProperty(prop)
        val = getattr(self.obj, prop)
        unit = None
        if newType == "App::PropertyQuantity":
            unit = getattr(self.obj, prop).Unit
        self.obj.removeProperty(prop)
        self.obj.addProperty(newType, prop, group, docu)
        try:
            if unit:
                setattr(self.obj, prop, unit)
            setattr(self.obj, prop, val)
        except:
            FreeCAD.Console.PrintError(f"""
DynamicData: Unable to reset property value {val} for new property of type {newType}
for property {prop} of {self.obj.Label}, using default value for properties of
this type. You will need to set the value manually.\n""")

        if self.obj in FreeCADGui.Selection.getSelection():
            FreeCADGui.Selection.removeSelection(self.obj)
            FreeCADGui.Selection.addSelection(self.obj)
        doc.recompute()
        return

    def IsActive(self):
        if not FreeCAD.ActiveDocument:
            return False
        selection = Gui.Selection.getSelection()
        if len(selection) == 1 and self.getDynamicProperties(selection[0]):
            self.obj = selection[0]
            return True
        #where nothing is selected and there is only one dd object, use that object
        if len(selection) == 0:
            dds = [obj for obj in FreeCAD.ActiveDocument.Objects if hasattr(obj,"DynamicData")]
            if len(dds) == 1:
                self.obj = dds[0]
                return True
        return False

#Gui.addCommand("DynamicDataRetypeProperty", DynamicDataRetypePropertyCommandClass())
########################################################################################

# Edit a custom dynamic Quantity property

class DynamicDataEditQuantityPropertyCommandClass(DynamicDataBaseCommandClass):
    """Edit Quantity Property Command"""
    def __init__(self):
        self.obj = None

    def GetResources(self):
        return {'Pixmap'  : os.path.join(iconPath , 'EditQuantity.svg'),
                'MenuText': "Edit &Quantity Property",
                'Accel'   : "Ctrl+Shift+D,Q",
                'ToolTip' : "Allows to change unit type of dynamic Quantity property"}

    # takes a list of property name strings and return only those that are of type
    # App::PropertyQuantity
    def filterForQuality(self, obj):
        props = self.getDynamicProperties(obj)
        quality_props = [p for p in props if obj.getTypeIdOfProperty(p) == "App::PropertyQuantity"]
        return quality_props

    def getProperty(self, obj):
        props = self.filterForQuality(obj) #returns only Quality properties
        if props:
            items = props
            if len(items) == 1:
                return items[0]
            item, ok = QtGui.QInputDialog.getItem(FreeCADGui.getMainWindow(), "Edit Quantity", "Select Quantity property to edit:", items, editable=False)
            if not ok:
                return []
            return item
        else:
            FreeCAD.Console.PrintError(f"{obj.Label} has no dynamic Quality properties to edit\n")
            return None

    def Activated(self):
        doc = self.obj.Document
        prop = self.getProperty(self.obj) #string name of property
        if not prop:
            return
        dialog = QuantityPropertyEditor(self.obj, prop, self, Gui.getMainWindow())
        dialog.exec()

        if self.obj in FreeCADGui.Selection.getSelection():
            FreeCADGui.Selection.removeSelection(self.obj)
            FreeCADGui.Selection.addSelection(self.obj)
        doc.recompute()
        return

    def IsActive(self):
        if not FreeCAD.ActiveDocument:
            return False
        selection = Gui.Selection.getSelection()
        if len(selection) == 1 and self.filterForQuality(selection[0]):
            self.obj = selection[0]
            return True
        #where nothing is selected and there is only one dd object, use that object
        if len(selection) == 0:
            dds = [obj for obj in FreeCAD.ActiveDocument.Objects if hasattr(obj,"DynamicData")]
            if len(dds) == 1:
                self.obj = dds[0]
                if self.filterForQuality(self.obj):
                    return True
        return False

#Gui.addCommand("DynamicDataEditQuantityProperty", DynamicDataEditQuantityPropertyCommandClass())
########################################################################################

# Set the tooltip of a dynamic property

class DynamicDataSetTooltipCommandClass(DynamicDataBaseCommandClass):
    """Set Tooltip Command"""
    def __init__(self):
        self.obj = None

    def GetResources(self):
        return {'Pixmap'  : os.path.join(iconPath , 'SetTooltip.svg'),
                'MenuText': "Se&t Tooltip",
                'Accel'   : "Ctrl+Shift+D,T",
                'ToolTip' : "Set the tooltip of a dynamic property"}

    def getProperty(self,obj):
        props = self.getDynamicProperties(obj)
        if props:
            items = props
            if len(items) == 1:
                return items[0]
            item, ok = QtGui.QInputDialog.getItem(FreeCADGui.getMainWindow(), "Set tooltip", "Select property to set tooltip for:", items, editable=False)
            if not ok:
                return []
            return item
        else:
            FreeCAD.Console.PrintError(f"{obj.Label} has no dynamic properties whose tooltips may be set\n")

    def getNewTooltip(self, obj, prop):
        """get from user new tooltip for this property"""
        curTip = obj.getDocumentationOfProperty(prop)
        newTip, ok = QtGui.QInputDialog.getMultiLineText(FreeCADGui.getMainWindow(), "Set tooltip", f"Enter new tooltip for {prop}:", curTip)
        if not ok:
            return curTip
        else:
            return newTip

    def Activated(self):
        doc = self.obj.Document
        prop = self.getProperty(self.obj) #string name of property
        if not prop:
            return
        docu = self.obj.getDocumentationOfProperty(prop)
        newTip = self.getNewTooltip(self.obj, prop)
        if newTip == docu:
            return
        doc.openTransaction(f"Set tooltip of {prop}")
        self.obj.setDocumentationOfProperty(prop, newTip)
        doc.commitTransaction()
        #refresh property view
        if self.obj in FreeCADGui.Selection.getSelection():
            FreeCADGui.Selection.removeSelection(self.obj)
            FreeCADGui.Selection.addSelection(self.obj)
        doc.recompute()
        return

    def IsActive(self):
        if not FreeCAD.ActiveDocument:
            return False
        selection = Gui.Selection.getSelection()
        if len(selection) == 1 and self.getDynamicProperties(selection[0]):
            self.obj = selection[0]
            return True
        #where nothing is selected and there is only one dd object, use that object
        if len(selection) == 0:
            dds = [obj for obj in FreeCAD.ActiveDocument.Objects if hasattr(obj,"DynamicData")]
            if len(dds) == 1:
                self.obj = dds[0]
                return True
        return False

#Gui.addCommand("DynamicDataSetTooltip", DynamicDataSetTooltipCommandClass())


########################################################################################
# Remove custom dynamic property


class DynamicDataRemovePropertyCommandClass(DynamicDataBaseCommandClass):
    """Remove Property Command"""

    def __init__(self):
        self.obj = None

    def GetResources(self):
        return {'Pixmap'  : os.path.join( iconPath , 'RemoveProperty.svg'),
                'MenuText': "Remo&ve Property",
                'Accel'   : "Ctrl+Shift+D,V",
                'ToolTip' : "Remove a custom property from the DynamicData object"}

    def getProperties(self,obj):
        """get all dynamic properties, and let user select the ones to remove in a dialog"""
        props = [p for p in obj.PropertiesList if self.isDynamic(obj, p)]
        return self.getSelectedObjects(props, "Select dynamic properties to remove", checkAll=False)

    def Activated(self):
        doc = self.obj.Document
        selection = Gui.Selection.getSelection()
        #remove the property
        window = QtGui.QApplication.activeWindow()
        items = self.getProperties(self.obj)
        if len(items) == 0: #user canceled
            return
        doc.openTransaction("Remove properties")
        for item in items:
            try:
                self.obj.removeProperty(item)
            except Exception as ex:
                FreeCAD.Console.PrintError(f"DynamicData::Exception cannot remove {item}\n{ex}")
        doc.commitTransaction()
        if self.obj in selection: #refreshes property view
            FreeCADGui.Selection.removeSelection(self.obj)
            FreeCADGui.Selection.addSelection(self.obj)
        doc.recompute()
        return

    def IsActive(self):
        if not FreeCAD.ActiveDocument:
            return False
        selection = Gui.Selection.getSelection()
        if len(selection) == 1 and self.getDynamicProperties(selection[0]):
            self.obj = selection[0]
            return True
        #where nothing is selected and there is only one dd object, use that object
        if len(selection) == 0:
            dds = [obj for obj in FreeCAD.ActiveDocument.Objects if hasattr(obj,"DynamicData")]
            if len(dds) == 1:
                self.obj = dds[0]
                return True
        return False

#Gui.addCommand("DynamicDataRemoveProperty", DynamicDataRemovePropertyCommandClass())

########################################################################################
# Import aliases from spreadsheet


class DynamicDataImportAliasesCommandClass(DynamicDataBaseCommandClass):
    """Import Aliases Command"""

    def GetResources(self):
        return {'Pixmap'  : os.path.join( iconPath , 'ImportAliases.svg'),
                'MenuText': "&Import Aliases",
                'ToolTip' : "Import aliases from selected spreadsheet(s) into selected dd object"}

    def getExpression(self, sheet, alias, aliases):
        """Get the expression if there is one, modify it, and return it, else None if there is no expression."""

        cell = sheet.getCellFromAlias(alias)  # e.g. "B2"
        contents = sheet.getContents(cell)
        #if an expression contents will be for example: "=B2 + 3 * Box.Height"
        #this must be modified to be: "href(<<Spreadsheet.Label>>.B2) + 3 * Box.Height"
        #aliases must also be wrapped in href() and prepended with the sheet label)

        if not contents.startswith("="):
            return None #not an expression

        #remove the '='
        expression = contents[1:].strip()

        #match valid cell references like "B2", "ZY179"
        #note that spreadsheet validation disallows these to be aliases, but we
        #treat them the same anyway, so we don't care either way'
        cellRefPattern = re.compile(r'\b[A-Z]+[0-9]+\b')

        #split the expression into tokens (delimited by spaces)
        tokens = expression.split()

        moddedTokens = []
        for token in tokens:
            if token in aliases:
                moddedTokens.append(f'href(<<{sheet.Label}>>.{token})')
            #check if valid cell reference
            elif cellRefPattern.match(token):
                moddedTokens.append(f'href(<<{sheet.Label}>>.{token})')
            else:
                #all else unchanged
                moddedTokens.append(token)

        newExpression = ' '.join(moddedTokens)
        return newExpression

    def Activated(self):

        doc = self.dd.Document
        selection = Gui.Selection.getSelectionEx()
        if not selection:
            return

        #sanity check
        window = QtGui.QApplication.activeWindow()
        items = ["Do the import, I know what I\'m doing","Cancel"]
        item, ok = QtGui.QInputDialog.getItem(window,'DynamicData: Sanity Check',
"""Warning: This will modify your spreadsheet.  Undo with Ctrl+Z Undo if it doesn't look right.

It will import the aliases from the spreadsheet and reset them to
point to the dd object.  After the import is done you should make any changes
to the dd property rather than to the alias cell in the spreadsheet.

Expressions are now imported as expressions wrapped inside href() to prevent
circular reference errors.

You should still keep your spreadsheet because other expressions referencing aliases in the
spreadsheet will still be referencing them.  The difference is now the spreadsheet cells
will be referencing the dd object.  Again, make any changes to the dd property, not to the spreadsheet.

For example:
Dependency graph:
before import: constraint -> spreadsheet
after import: constraint -> spreadsheet -> dd object

You can undo this operation using FreeCAD's Undo function, but you should probably
save your document before proceeding.""",
items, 0, False, windowFlags)
        if not ok or item == items[-1]:
            return
        doc.openTransaction("dd Import Aliases") #setup undo
        aliases=[]
        for sheet in self.sheets:
            for line in sheet.cells.Content.splitlines():
                if "<Cells Count=" in line or "</Cells>" in line:
                    continue
                if not "alias=" in line:
                    continue
                idx = line.find("alias=\"")+len("alias=\"")
                idx2 = line.find("\"",idx)
                if not line[idx:idx2][-1]=="_": #skip aliases that end in an underscore
                    aliases.append(line[idx:idx2])
                else:
                    FreeCAD.Console.PrintWarning('DynamicData: skipping alias \"'+line[idx:idx2]+'\" because it ends in an underscore (_).\n')

            for alias in aliases:
                atr = getattr(sheet,alias)
                if "Base.Quantity" in str(type(atr)):
                    #handle quantity types
                    propertyType = atr.Unit.Type #e.g. 'Length'
                    #handle inconsistencies in naming convention between unit types and property types
                    if 'Velocity' in propertyType:
                        propertyType='Speed'
                    userString = atr.UserString
                elif "'float\'" in str(type(atr)):
                    #handle float types
                    propertyType='Float'
                    userString=atr
                elif "'int\'" in str(type(atr)):
                    #handle int types (actually, just treat them as floats
                    #since many users no doubt will expect this behavior for imported aliases)
                    propertyType='Float'
                    userString=atr
                elif "unicode" in str(type(atr)) or '<class \'str\'>' in str(type(atr)):
                    #handle unicode string types
                    propertyType='String'
                    userString=atr
                else:
                    FreeCAD.Console.PrintError('DynamicData: please report: unknown property type error importing alias from spreadsheet ('+str(type(atr))+')\n')
                    continue

                name = self.fixName(self.dd, alias)
                if not hasattr(self.dd, name): #avoid adding the same property again
                    self.dd.addProperty('App::Property'+propertyType, name, sheet.Label, propertyType)
                    setattr(self.dd,name,userString)
                    FreeCAD.Console.PrintMessage(f"DynamicData: adding property: {name} to {self.dd.Label}, resetting spreadsheet: \
                        {sheet.Label}.{alias} to point to {self.dd.Label}.{name}\n")
                    expr = self.getExpression(sheet, alias, aliases)
                    sheet.set(alias, f"={self.dd.Label}.{name}")

                    if expr: #will be None if not an expression
                        self.dd.setExpression(name, expr)
                else:
                    FreeCAD.Console.PrintWarning(f"DynamicData: skipping existing property: {name}\n")
                continue

        doc.commitTransaction()
        doc.recompute()
        if len(aliases) == 0:
            FreeCAD.Console.PrintMessage('DynamicData: No aliases found.\n')
            return
        return

    def IsActive(self):
        self.sheets = []
        self.dd = None
        selection = Gui.Selection.getSelection()
        if not selection:
            return
        self.sheets = [obj for obj in selection if obj.isDerivedFrom("Spreadsheet::Sheet")]
        dds = [obj for obj in selection if not obj in self.sheets]
        if len(dds) == 1:
            self.dd = dds[0]
        else:
            return False
        if len(self.sheets) == 0:
            return False

        return True

#Gui.addCommand("DynamicDataImportAliases", DynamicDataImportAliasesCommandClass())



########################################################################################
# Import named constraints from sketch


class DynamicDataImportNamedConstraintsCommandClass(DynamicDataBaseCommandClass):
    """Import Named Constraints Command"""

    def __init__(self):
        self.dd = None
        self.sketches = []

    def GetResources(self):
        return {'Pixmap'  : os.path.join( iconPath , 'ImportNamedConstraints.svg'),
                'MenuText': "&Import Named Constraints",
                'ToolTip' : "Import named constraints from selected sketch(es) into selected dd object"}

    def getExpression(self, sketch, constraintName):
        """Check if sketch.Constraints.constraintName has an expression, if not return None"""
        #pattern to find ".Constraints" at the start or preceded by a space
        constraints_pattern = rf'(^|\s)(\.Constraints\.\S+)'

        for name, value in sketch.ExpressionEngine:
            if name.endswith(constraintName):
                #replace ".Constraints" at the start or after a space with "<<sketch.Label>>.Constraints"
                expr = re.sub(constraints_pattern, rf'\1<<{sketch.Label}>>\2', value)
                #print(f"expr = {expr} before lambda")
                #pattern to find any sketch's ".Constraints.xxx" and wrap it in href()
                #assumes Constraints.xxx is followed by a space or is at the end of the string
                expr = re.sub(r'\b(\S+\.Constraints\.\S+)\b', lambda m: f"href({m.group(0)})", expr)
                #print(f"expr = {expr} after lambda")
                #above sometimes gives <<href(sketchLabel>>.Constraints...)
                expr = expr.replace("<<href(", "href(<<")
                #print(f"massaged expr = {expr}")
                return expr
        return None

    def Activated(self):
        doc = FreeCAD.ActiveDocument
        # should never get here, so no need for this code -- command won't be active in these cases
        # if len(sketches)==0:
        #     #todo: handle no selected sketches.  For now, just return
        #     FreeCAD.Console.PrintMessage("DynamicData: No selected sketch(es)\n")
        #     return
        # if not self.dd:
        #     #todo: handle no dd object selected.  For now, just return
        #     FreeCAD.Console.PrintMessage("DynamicData: No selected dd object\n")
        #     return

        #sanity check
        window = QtGui.QApplication.activeWindow()
        items = ["Do the import, I know what I'm doing","Cancel"]
        item, ok = QtGui.QInputDialog.getItem(window,'DynamicData: Sanity Check',
"""Warning: This will modify your sketch.

It will import the named constraints from the sketch and reset them to
point to the dd object.  After the import is done you should make changes
to the dd object property rather than to the constraint itself.

If the constraint contains an expression, the expression will be copied over to
the new dd property, otherwise the import will be by value.  These references
must be placed inside href() wrappers to prevent circular references, but this
can sometimes lead to the dd object still being touched after a recompute, so
you might get those error messages.  These can be ignored except they are telling
you to manually recompute the dd object so it finishes getting updated.

Constraint names ending in underscore (_) will be ignored.
Sketch labels ending in underscore (_) are also ignored.

This operation can be undone.  It is advised to save your document before doing the import.""",
items, 0 , False, windowFlags)
        if not ok or item == items[-1]:
            return
        FreeCAD.ActiveDocument.openTransaction("dd Import Constraints") #setup undo
        constraints=[]
        for sketch in self.sketches:
            for con in sketch.Constraints:
                if not con.Name or con.Name[-1:]=='_': #ignore constraint names ending in underscore
                    continue
                if not con.Driving:
                    FreeCAD.Console.PrintWarning(f"\
DynamicData: Skipping reference mode constraint: {con.Name} because linking by expression would cause a cyclic \
dependency and linking by value would produce an incorrect value should the reference value change.\n")
                    continue
                expr = self.getExpression(sketch, con.Name)
                # print(f"expr = {expr}, sketch.Label = {sketch.Label}, con.Name = {con.Name}")
                constraints.append({'expression':expr, 'constraintName':con.Name,'value':con.Value,\
                            'constraintType':con.Type,'sketchLabel':sketch.Label, 'sketch':sketch, \
                            'driving': con.Driving})

        if len(constraints) == 0:
            FreeCAD.Console.PrintMessage('DynamicData: No named constraints found.\n')
            return

        for con in constraints:
            propertyType = "Length"
            value = con['value']
            if con['constraintType'] == 'Angle':
                propertyType = "Angle"
                value *= (180.0 / math.pi)

            name = self.fixName(self.dd, con['constraintName'])
            importedName = con['sketchLabel'] + name[0].upper() + name[1:]

            if not self.isValidName(self.dd, con['constraintName']):
                for idx,constraint in enumerate(sketch.Constraints):
                    if constraint.Name == con['constraintName']:
                        sketch.renameConstraint(idx, name)
                        FreeCAD.Console.PrintWarning(f"DynamicData: Renaming invalid constraint name: {con['constraintName']} to {name}\n")
                        break
            if not hasattr(self.dd,importedName): #avoid adding the same property again
                self.dd.addProperty(f"App::Property{propertyType}", importedName, con['sketchLabel'],f"[{propertyType}] constraint type: [{con['constraintType']}]")
                setattr(self.dd, importedName, value)
                self.dd.setExpression(importedName, con['expression'])
                FreeCAD.Console.PrintMessage(f"DynamicData: adding property: {importedName} to dd object\n")
                sketch = con['sketch']
                sketch.setExpression(f"Constraints.{name}", f"<<{self.dd.Label}>>.{importedName}")
            else:
                FreeCAD.Console.PrintWarning(f"DynamicData: skipping existing property: {name}\n")
        FreeCAD.ActiveDocument.commitTransaction()
        doc.recompute()
        return

    def IsActive(self):
        self.dd = None
        self.sketches = []
        doc = FreeCAD.ActiveDocument
        selection = Gui.Selection.getSelection()
        if not selection:
            return False
        self.sketches = [obj for obj in selection if obj.isDerivedFrom("Sketcher::SketchObject") and obj.Label[-1] != '_']
        if len(self.sketches) == 0:
            return False
        dds = [obj for obj in selection if not obj in self.sketches]
        if not len(dds) == 1:
            return False
        self.dd = dds[0]
        return True

#Gui.addCommand("DynamicDataImportNamedConstraints", DynamicDataImportNamedConstraintsCommandClass())


########################################################################################
# Copy Property To and/or From dd <--> other object


class DynamicDataCopyPropertyCommandClass(DynamicDataBaseCommandClass):
    """Copy Property Command"""
    class CopyDlg(QtGui.QDialog):

        pg = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/DynamicData")

        def __init__(self, cmd, obj1, obj2):
            super(DynamicDataCopyPropertyCommandClass.CopyDlg, self).__init__(Gui.getMainWindow())
            self.setAttribute(QtCore.Qt.WA_WindowPropagation, True)
            self.setWindowTitle(f"DynamicData v{__version__} Copy / Set / Bind")
            icon = QtGui.QIcon(os.path.join(iconPath, 'CopyProperty.svg'))
            self.setWindowIcon(icon)
            self.applied = False #apply button clicked
            self.obj1 = obj1
            self.obj2 = obj2 if obj2 else obj1
            self.cmd = cmd
            self.blockSignals(True)
            self.layout = QtGui.QGridLayout()
            for ii in range(1,10):
                self.layout.setRowStretch(ii, 1)
            self.layout.setRowStretch(0, 0)
            self.setLayout(self.layout)
            label = self.obj1.Label
            name = self.obj1.Name
            same = bool(label == name)
            label = label if same else f"{label} ({name})"
            self.obj1Label = QtGui.QLabel(label)
            self.layout.addWidget(self.obj1Label, 0, 0, 1, 2)

            label = self.obj2.Label if self.obj2 else self.obj1.Label
            name = self.obj2.Name if self.obj2 else self.obj1.Name
            same = bool(label == name)
            label = label if same else f"{label} ({name})"
            self.obj2Label = QtGui.QLabel(label)
            self.layout.addWidget(self.obj2Label, 0, 3, 1, 2)

            self.obj1List = QtGui.QListWidget()
            self.obj1List.itemSelectionChanged.connect(self.updateStatus)
            self.layout.addWidget(self.obj1List, 1, 0, 9, 2)
            self.obj2List = QtGui.QListWidget()
            self.obj2List.itemSelectionChanged.connect(self.updateStatus)
            self.layout.addWidget(self.obj2List, 1, 3, 9, 2)
            self.fillUpList(self.obj1, self.obj1List, 1)
            self.fillUpList(self.obj2, self.obj2List, 2)

            self.btnGroup = QtGui.QButtonGroup()
            self.btnGroup.buttonClicked.connect(self.radioBtnClicked)
            self.copyRightBtn = QtGui.QRadioButton("Copy ->")
            self.copyRightBtn.setChecked(True)
            self.btnGroup.addButton(self.copyRightBtn)
            self.copyRightBtn.setToolTip(f"""
Arrow points in direction of data flow.
Creates copy of selected property in {self.obj1.Label} -> to new property of same type in {self.obj2.Label}""")
            self.copyRightBtn.setObjectName("copyRightBtn")
            self.layout.addWidget(self.copyRightBtn, 1, 2, 1, 1)
            self.copyLeftBtn = QtGui.QRadioButton("<- Copy")
            self.btnGroup.addButton(self.copyLeftBtn)
            self.copyLeftBtn.setToolTip(f"""
Arrow points in direction of data flow.
Creates new property in {self.obj1.Label} <- from selected property of {self.obj2.Label}""")
            self.copyLeftBtn.setObjectName("copyLeftBtn")
            self.layout.addWidget(self.copyLeftBtn, 2, 2, 1, 1)

            self.setRightBtn = QtGui.QRadioButton("Set ->")
            self.btnGroup.addButton(self.setRightBtn)
            self.setRightBtn.setToolTip(f"""
Arrow points in direction of data flow.
Sets selected existing property in {self.obj2.Label} to value of selected property in {self.obj1.Label}""")
            self.setRightBtn.setObjectName("setRightBtn")
            self.layout.addWidget(self.setRightBtn, 3, 2, 1, 1)
            self.setLeftBtn = QtGui.QRadioButton("<- Set")
            self.btnGroup.addButton(self.setLeftBtn)
            self.setLeftBtn.setToolTip(f"Sets selected existing property in {self.obj1.Label} to value of selected property in {self.obj2.Label}")
            self.setLeftBtn.setObjectName("setLeftBtn")
            self.layout.addWidget(self.setLeftBtn, 4, 2, 1, 1)

            self.bindRightBtn = QtGui.QRadioButton("Bind to ->")
            self.btnGroup.addButton(self.bindRightBtn)
            self.bindRightBtn.setToolTip(f"""
Arrow points in direction of binding, left is bound to right.
Bind selected property of {self.obj1.Label} to selected property of {self.obj2.Label} via Expressions""")
            self.bindRightBtn.setObjectName("bindRightBtn")
            self.layout.addWidget(self.bindRightBtn, 5, 2, 1, 1)
            self.bindLeftBtn = QtGui.QRadioButton("<- Bind to")
            self.btnGroup.addButton(self.bindLeftBtn)
            self.bindLeftBtn.setToolTip(f"""
Arrow points in direction of binding, right is bound to left.
Bind selected property of {self.obj2.Label} to selected property of {self.obj1.Label} via Expressions""")
            self.bindLeftBtn.setObjectName("bindLeftBtn")
            self.layout.addWidget(self.bindLeftBtn, 6, 2, 1, 1)

            self.breakBindRightBtn = QtGui.QRadioButton("Break binding ->")
            self.btnGroup.addButton(self.breakBindRightBtn)
            self.breakBindRightBtn.setToolTip(f"""
Arrow points to object being affected.
Break expression binding for selected property of {self.obj2.Label}""")
            self.breakBindRightBtn.setObjectName("breakBindRightBtn")
            self.layout.addWidget(self.breakBindRightBtn, 7, 2, 1, 1)
            self.breakBindLeftBtn = QtGui.QRadioButton("<- Break binding")
            self.btnGroup.addButton(self.breakBindLeftBtn)
            self.breakBindLeftBtn.setToolTip(f"""
Arrow points to object being affected.
Break expression binding for selected property of {self.obj1.Label}""")
            self.breakBindLeftBtn.setObjectName("breakBindLeftBtn")
            self.layout.addWidget(self.breakBindLeftBtn, 8, 2, 1, 1)

            self.statusLabel = QtGui.QLabel()
            self.statusLabel.setToolTip("Messages go here: blue text = normal message, red text = critical error in proposed action.")
            self.layout.addWidget(self.statusLabel, 11, 0, 2, 5)

            self.buttons = QtGui.QDialogButtonBox(
                QtGui.QDialogButtonBox.Ok.__or__(QtGui.QDialogButtonBox.Cancel),
                QtCore.Qt.Horizontal, self)
            self.okBtn = self.buttons.button(QtGui.QDialogButtonBox.Ok)
            self.okBtn.setText(self.copyRightBtn.text())
            self.okBtn.setToolTip("Apply action and close dialog")
            self.applyBtn = QtGui.QPushButton("Apply")
            self.buttons.addButton(self.applyBtn, QtGui.QDialogButtonBox.ApplyRole)
            # --- Container for checkbox + button box ---
            hbox = QtGui.QHBoxLayout()

            # Checkbox on the left
            self.byExpressionCheckBox = QtGui.QCheckBox("Copy expressions")
            self.byExpressionCheckBox.setToolTip(
                "If checked, properties that have expressions are set as expressions on the other side."
            )
            self.byExpressionCheckBox.stateChanged.connect(self.checkBoxClicked)
            self.byExpressionCheckBox.setChecked(self.pg.GetBool("UseExpression", False))
            self.byExpressionCheckBox.setObjectName("byExpressionCheckBox")
            self.byExpressionCheckBox.setEnabled(False)  # initially disabled

            hbox.addWidget(self.byExpressionCheckBox)

            # Spacer in between
            hbox.addStretch(1)

            # Button box (Ok / Cancel / Apply) on the right
            hbox.addWidget(self.buttons)

            # Put the whole row into the grid
            self.layout.addLayout(hbox, 14, 0, 1, 5)

            self.buttons.accepted.connect(self.accept)
            self.buttons.rejected.connect(self.reject)
            self.applyBtn.clicked.connect(self.apply)
            self.blockSignals(False)
            self.updateStatus()

        @property
        def Obj1Item(self):
            """currently selected item, might be None"""
            return self.obj1List.currentItem()

        @property
        def Obj2Item(self):
            """currently selected item, might be None"""
            return self.obj2List.currentItem()

        @property
        def Obj1IsView(self):
            """boolean, true if obj1 selected property is a view property"""
            item = self.Obj1Item
            if not item:
                return False
            txt = item.text()
            return txt.startswith("(view) ")

        @property
        def Obj2IsView(self):
            """boolean, true if obj2 selected property is a view property"""
            item = self.Obj2Item
            if not item:
                return False
            txt = item.text()
            return txt.startswith("(view) ")

        @property
        def Obj1PropName(self):
            """property name selected in left list"""
            item = self.Obj1Item
            if not item:
                return None
            txt = item.text()
            if txt.startswith("(view) "):
                return txt[7:]
            else:
                return txt

        @property
        def Obj2PropName(self):
            """property name selected in right list"""
            item = self.Obj2Item
            if not item:
                return None
            txt = item.text()
            if txt.startswith("(view) "):
                return txt[7:]
            else:
                return txt

        @property
        def Obj1Group(self):
            """group of the currently selected property"""
            item = self.Obj1Item
            if not item:
                return None
            if self.Obj1IsView:
                obj = self.obj1.ViewObject
            else:
                obj = self.obj1
            grp = obj.getGroupOfProperty(self.Obj1PropName)
            return grp if grp else "Base"

        @property
        def Obj2Group(self):
            """group of the currently selected property"""
            item = self.Obj2Item
            if not item:
                return None
            if self.Obj2IsView:
                obj = self.obj2.ViewObject
            else:
                obj = self.obj2
            grp = obj.getGroupOfProperty(self.Obj2PropName)
            return grp if grp else "Base"

        @property
        def Obj1Value(self):
            """value of selected property"""
            item = self.Obj1Item
            if not item:
                return None
            if not self.Obj1IsView:
                return getattr(self.obj1, self.Obj1PropName)
            else:
                try:
                    return getattr(self.obj1.ViewObject, self.Obj1PropName)
                except:
                    return "No python counterpart"

        @property
        def Obj2Value(self):
            """value of selected property"""
            item = self.Obj2Item
            if not item:
                return None
            if not self.Obj2IsView:
                return getattr(self.obj2, self.Obj2PropName)
            else:
                try:
                    return getattr(self.obj2.ViewObject, self.Obj2PropName)
                except:
                    return "No python counterpart"

        @property
        def Obj1Type(self):
            """type id of selected property, with 'App::Property' prefix"""
            item = self.Obj1Item
            if not item:
                return None
            if not self.Obj1IsView:
                return self.obj1.getTypeIdOfProperty(self.Obj1PropName)
            else:
                return self.obj1.ViewObject.getTypeIdOfProperty(self.Obj1PropName)

        @property
        def Obj2Type(self):
            """type id of selected property, with 'App::Property' prefix"""
            item = self.Obj2Item
            if not item:
                return None
            if not self.Obj2IsView:
                return self.obj2.getTypeIdOfProperty(self.Obj2PropName)
            else:
                return self.obj2.ViewObject.getTypeIdOfProperty(self.Obj2PropName)

        @property
        def Obj1Expression(self):
            """expression engine value for this property, if any"""
            item = self.Obj1Item
            if not item:
                return None
            if self.Obj1IsView:
                return None
            expr = self.obj1.ExpressionEngine
            exp_dict = {xp[0]:xp[1] for xp in expr}
            if self.Obj1PropName in exp_dict:
                return exp_dict[self.Obj1PropName]
            else:
                return None

        @property
        def Obj2Expression(self):
            """expression engine value for this property, if any"""
            item = self.Obj2Item
            if not item:
                return None
            if self.Obj2IsView:
                return None
            expr = self.obj2.ExpressionEngine
            exp_dict = {xp[0]:xp[1] for xp in expr}
            if self.Obj2PropName in exp_dict:
                return exp_dict[self.Obj2PropName]
            else:
                return None

        @property
        def Obj1Tip(self):
            """documentation of property, tooltip shown"""
            item = self.Obj1Item
            if not item:
                return None
            if not self.Obj1IsView:
                return self.obj1.getDocumentationOfProperty(self.Obj1PropName)
            else:
                return self.obj1.ViewObject.getDocumentationOfProperty(self.Obj1PropName)

        @property
        def Obj2Tip(self):
            """documentation of property, tooltip shown"""
            item = self.Obj2Item
            if not item:
                return None
            if not self.Obj2IsView:
                return self.obj2.getDocumentationOfProperty(self.Obj2PropName)
            else:
                return self.obj2.ViewObject.getDocumentationOfProperty(self.Obj2PropName)

        def radioBtnClicked(self, btn):
            self.updateOkButtonText()
            self.updateStatus()

        def checkBoxClicked(self, state):
            """called when checkbox is clicked, updates ok button text"""
            self.updateOkButtonText()
            self.updateStatus()

        def updateOkButtonText(self):
            btn = self.btnGroup.checkedButton()
            text = btn.text()
            if self.hasExpr() and self.byExpressionCheckBox.isChecked():
                text += " (Expr)"
            self.okBtn.setText(text)

        def updateStatus(self):
            """updates the status label to give a preview of the action to be performed"""
            if not hasattr(self, "btnGroup"):
                return #not fully initialized yet
            vobj1 = "" if not self.Obj1IsView else ".ViewObject"
            vobj2 = "" if not self.Obj2IsView else ".ViewObject"

            cyclicMatch1 = bool(self.obj2 in self.obj1.InListRecursive) #if true, obj2 depends on obj1, so obj1 cannot bind to obj2
            cyclicMatch2 = bool(self.obj1 in self.obj2.InListRecursive)
            cyclicMsg1 = f"\nCircular dependency because {self.obj2.Label} already depends on {self.obj1.Label}." if cyclicMatch1 else ""
            cyclicMsg2 = f"\nCircular dependency because {self.obj1.Label} already depends on {self.obj2.Label}." if cyclicMatch2 else ""

            typeMismatch = bool(self.Obj1Type != self.Obj2Type)
            typeMsg = f"\nType mismatch detected: {self.Obj1Type} and {self.Obj2Type}" if typeMismatch else ""
            typeClr = ["blue","red"][int(typeMismatch)]
            typeClr1 = ["blue","red"][int(typeMismatch or cyclicMatch1)]
            typeClr2 = ["blue","red"][int(typeMismatch or cyclicMatch2)]

            cyclicMatch1 = bool(self.obj2 in self.obj1.InListRecursive) #if true, obj2 depends on obj1, so obj1 cannot bind to obj2
            cyclicMatch2 = bool(self.obj1 in self.obj2.InListRecursive)
            cyclicMsg1 = f"\nCircular dependency because {self.obj2.Label} already depends on {self.obj1.Label}." if cyclicMatch1 else ""
            cyclicMsg2 = f"\nCircular dependency because {self.obj1.Label} already depends on {self.obj2.Label}." if cyclicMatch2 else ""
            cyclicClr1 = ["blue","red"][int(cyclicMatch1 or typeMismatch)]
            cyclicClr2 = ["blue","red"][int(cyclicMatch2 or typeMismatch)]
            radioBtn = self.btnGroup.checkedButton()
            msg = ""
            value_or_expression = "value"
            if radioBtn.objectName() in ["setLeftBtn", "setRightBtn", "copyLeftBtn", "copyRightBtn"]:
                if self.hasExpr():
                    self.byExpressionCheckBox.setEnabled(True)
                    if self.byExpressionCheckBox.isChecked():
                        value_or_expression = "expression"
                else:
                    self.byExpressionCheckBox.setEnabled(False)
            elif radioBtn.objectName() in ["bindLeftBtn", "bindRightBtn", "breakBindLeftBtn", "breakBindRightBtn"]:
                self.byExpressionCheckBox.setEnabled(False)
            copyLeftMsg = (f"Copy {self.obj2.Label}{vobj2}.{self.Obj2PropName} {value_or_expression} to a new property in {self.obj1.Label}","blue")
            copyRightMsg = (f"Copy {self.obj1.Label}{vobj1}.{self.Obj1PropName} {value_or_expression} to a new property in {self.obj2.Label}","blue")
            setLeftMsg = (f"Set {self.obj1.Label}{vobj1}.{self.Obj1PropName} to {value_or_expression} of {self.obj2.Label}{vobj2}.{self.Obj2PropName}{typeMsg}",typeClr)
            setRightMsg = (f"Set {self.obj2.Label}{vobj2}.{self.Obj2PropName} to {value_or_expression} of {self.obj1.Label}{vobj1}.{self.Obj1PropName}{typeMsg}",typeClr)
            if not vobj2:
                bindLeftMsg = (f"Bind {self.obj2.Label}.{self.Obj2PropName} to {self.obj1.Label}.{self.Obj1PropName}{typeMsg}{cyclicMsg2}",typeClr2)
            else:
                bindLeftMsg = (f"Cannot bind {self.obj2.Label}{vobj2}.{self.Obj2PropName} because it is a view object property.{typeMsg}","red")
            if not vobj1:
                bindRightMsg = (f"Bind {self.obj1.Label}.{self.Obj1PropName} to {self.obj2.Label}.{self.Obj2PropName}{typeMsg}{cyclicMsg1}",typeClr1)
            else:
                bindRightMsg = (f"Cannot bind {self.obj1.Label}{vobj1}.{self.Obj1PropName} because it is a view object property.","red")
            if self.Obj1Expression:
                breakBindLeftMsg = (f"Break binding of {self.obj1.Label}.{self.Obj1PropName}.","blue")
            else:
                breakBindLeftMsg = (f"No expression binding to break for {self.obj1.Label}.{self.Obj1PropName}.","red")
            if self.Obj1IsView:
                breakBindLeftMsg = (breakBindLeftMsg[0] + "\nView objects cannot be bound or unbound via expressions", "red")
            if self.Obj2Expression:
                breakBindRightMsg = (f"Break binding of {self.obj2.Label}.{self.Obj2PropName}.","blue")
            else:
                breakBindRightMsg = (f"No expression binding to break for {self.obj2.Label}.{self.Obj2PropName}.","red")
            if self.Obj2IsView:
                breakBindRightMsg = (breakBindRightMsg[0] + "\nView objects cannot be bound or unbound via expressions", "red")

            msg_map = {
                "copyLeftBtn" : copyLeftMsg,
                "copyRightBtn" : copyRightMsg,
                "setLeftBtn" : setLeftMsg,
                "setRightBtn" : setRightMsg,
                "bindLeftBtn" : bindLeftMsg,
                "bindRightBtn" : bindRightMsg,
                "breakBindLeftBtn" : breakBindLeftMsg,
                "breakBindRightBtn" : breakBindRightMsg,
            }

            dq = "\"" #double quote
            self.updateOkButtonText()
            self.okBtn.setToolTip(f"Apply {dq}{radioBtn.text()}{dq} action and close dialog")
            self.applyBtn.setToolTip(f"Apply {dq}{radioBtn.text()}{dq} action and reopen dialog")
            msgTuple = msg_map[radioBtn.objectName()]
            self.statusLabel.setStyleSheet(f"color:{msgTuple[1]};")
            self.statusLabel.setText(f"{msgTuple[0]}{msg}")

        def hasExpr(self):
            btn = self.btnGroup.checkedButton()
            return btn and btn.objectName() in ["setLeftBtn", "copyLeftBtn"] and not self.Obj1IsView and self.Obj2Expression or \
                    btn.objectName() in ["setRightBtn", "copyRightBtn"] and not self.Obj2IsView and self.Obj1Expression

        def validateExpr(self, srcObj, dstObj, expr):
            replaceLocalRe = re.compile(f"(?<!\\w\\.)\\.?({'|'.join(srcObj.PropertiesList)})\\b")
            previous = expr
            failed = False
            try:
                label = " " in srcObj.Label and f"<<{srcObj.Label}>>" or srcObj.Label
                expr = replaceLocalRe.sub(f"{label}.\\1", expr)
                dstObj.evalExpression(expr) #will raise if invalid
            except Exception as e:
                FreeCAD.Console.PrintWarning(f"DynamicData: expression validation failed: {expr}\n{e}\n")
                failed = True
                expr = previous
            # qt dialog to edit expression if user wants
            if previous != expr or failed:
                new_expr, ok = QtGui.QInputDialog.getText(self, "Edit Ambiguous Local Expression",
                                                f"Edit expression with label added for {dstObj.Label}.{self.Obj1PropName if dstObj==self.obj1 else self.Obj2PropName}: ", text=expr)
                if not new_expr or not ok:
                    FreeCAD.Console.PrintError("DynamicData: operation cancelled by user.\n")
                expr = new_expr
            # no need to validate again, let setExpression handle it if it's bad
            return expr

        def getNewPropertyName(self, obj, candidate):
            """When creating a new property and already there is a property with that
            same name, we can ask the user for a preferred new property name"""
            new_candidate = self.cmd.getNewPropertyNameCandidate(obj, candidate)
            new_name, ok = QtGui.QInputDialog.getText(self, "Attribute already exists",
                                                    "Enter name for new property: ", text=new_candidate)
            if not new_name or not ok:
                return None

            return new_name

        def copyLeft(self):
            """copy the selected property from the list on the right to the object (self.obj1) on the left
            returns None if user aborts, False if there was some error, True on success
            """
            propName = self.getNewPropertyName(self.obj1, self.Obj2PropName)
            if not propName:
               return None
            try:
                self.obj1.addProperty(self.Obj2Type, propName, self.Obj2Group, self.Obj2Tip)
                typeId = self.obj2.getTypeIdOfProperty(self.Obj2PropName)
                if typeId == "App::PropertyQuantity":
                    unit = getattr(self.obj2, self.Obj2PropName).Unit
                    setattr(self.obj1, propName, unit)
            except:
                FreeCAD.Console.PrintError(f"DynamicData: Error adding {propName} to {self.obj1.Label}")
                return False
            if self.hasExpr() and self.byExpressionCheckBox.isChecked():
                try:
                    self.obj1.setExpression(propName, self.validateExpr(self.obj2, self.obj1, self.Obj2Expression))
                    return True
                except Exception as e:
                    FreeCAD.Console.PrintError(f"DynamicData: error {e} setting {self.obj1.Label}.{propName} to {self.Obj2Expression}\n")
                    return False
            else:
                try:
                    setattr(self.obj1, propName, self.Obj2Value)
                    return True
                except:
                    FreeCAD.Console.PrintError(f"DynamicData: Error setting {propName} to {self.Obj2Value}, but property was created.\n")
                    return False

        def copyRight(self):
            """copy the selected property from the list on the left to the object (self.obj2) on the right
            returns None if user aborts, False if there was some error, True on success
            """
            propName = self.getNewPropertyName(self.obj2, self.Obj1PropName)
            if not propName:
               return None

            try:
                self.obj2.addProperty(self.Obj1Type, propName, self.Obj1Group, self.Obj1Tip)
                typeId = self.obj1.getTypeIdOfProperty(self.Obj1PropName)
                if typeId == "App::PropertyQuantity":
                    unit = getattr(self.obj1, self.Obj1PropName).Unit
                    setattr(self.obj2, propName, unit)
            except:
                FreeCAD.Console.PrintError(f"DynamicData: Error adding {propName} to {self.obj2.Label}")
                return False
            if self.hasExpr() and self.byExpressionCheckBox.isChecked():
                try:
                    self.obj2.setExpression(propName, self.validateExpr(self.obj1, self.obj2, self.Obj1Expression))
                    return True
                except Exception as e:
                    FreeCAD.Console.PrintError(f"DynamicData: error {e} setting {self.obj2.Label}.{propName} to {self.Obj1Expression}\n")
                    return False
            else:
                try:
                    setattr(self.obj2, propName, self.Obj1Value)
                    return True
                except:
                    FreeCAD.Console.PrintError(f"DynamicData: Error setting {propName} to {self.Obj1Value}, but property was created.\n")
                    return False

        def setLeft(self):
            """sets an existing property of self.obj1 to the same value of selected property in right side list"""
            #first check that the property types are a match
            if self.Obj1Type != self.Obj2Type:
                FreeCAD.Console.PrintError(f"""
DynamicData: Type mismatch: {self.obj2.Label}.{self.Obj2PropName} is type {self.Obj2Type}
while {self.obj1.Label}.{self.Obj1PropName} is type {self.Obj1Type}""")
                return False

            #check for PropertyQuantity types, which need special handling
            if self.Obj1Type == "App::PropertyQuantity":
                unit = getattr(self.obj2, self.Obj2PropName).Unit
                setattr(self.obj1, self.Obj1PropName, unit) #we'll set value later

            #now check to see if the property is bound by an expression already
            if self.Obj1Expression:
                FreeCAD.Console.PrintWarning(f"""
DynamicData warning: {self.obj1.Label}.{self.Obj1PropName} was bound by an expression:\n{self.Obj1Expression}\nbut it has now been cleared.""")
                self.obj1.setExpression(self.Obj1PropName, None)
            if self.hasExpr() and self.byExpressionCheckBox.isChecked():
                try:
                    self.obj1.setExpression(self.Obj1PropName, self.validateExpr(self.obj2, self.obj1, self.Obj2Expression))
                    return True
                except Exception as e:
                    FreeCAD.Console.PrintError(f"DynamicData: error {e} setting {self.obj1.Label}.{self.Obj1PropName} to {self.Obj2Expression}\n")
                    return False
            else:
                try:
                    if not self.Obj2IsView:
                        setattr(self.obj1, self.Obj1PropName, self.Obj2Value)
                    else:
                        setattr(self.obj1.ViewObject, self.Obj1PropName, self.Obj2Value)
                    return True
                except Exception as e:
                    FreeCAD.Console.PrintError(f"DynamicData: error {e} setting {self.obj1.Label}.{self.Obj1PropName} to {self.Obj2Value}\n")
                    return False

        def setRight(self):
            """sets an existing property of self.obj2 to the same value of selected property in left side list"""
            #first check that the property types are a match
            if self.Obj1Type != self.Obj2Type:
                FreeCAD.Console.PrintError(f"""
DynamicData: Type mismatch: {self.obj2.Label}.{self.Obj2PropName} is type {self.Obj2Type}
while {self.obj1.Label}.{self.Obj1PropName} is type {self.Obj1Type}""")
                return False

            #check for PropertyQuantity types, which need special handling
            if self.Obj1Type == "App::PropertyQuantity":
                unit = getattr(self.obj1, self.Obj1PropName).Unit
                setattr(self.obj2, self.Obj2PropName, unit) #we'll set value later

            #now check to see if the property is bound by an expression already
            if self.Obj2Expression:
                FreeCAD.Console.PrintWarning(f"""
DynamicData warning: {self.obj2.Label}.{self.Obj2PropName} was bound by an expression:\n{self.Obj2Expression}\nbut it has now been cleared.""")
                self.obj2.setExpression(self.Obj2PropName, None)
            if not self.Obj1IsView and self.hasExpr() and self.byExpressionCheckBox.isChecked():
                try:
                    self.obj2.setExpression(self.Obj2PropName, self.validateExpr(self.obj1, self.obj2, self.Obj1Expression))
                    return True
                except Exception as e:
                    FreeCAD.Console.PrintError(f"DynamicData: error {e} setting {self.obj2.Label}.{self.Obj2PropName} to {self.Obj1Expression}\n")
                    return False
            else:
                try:
                    if not self.Obj1IsView:
                        setattr(self.obj2, self.Obj2PropName, self.Obj1Value)
                    else:
                        setattr(self.obj2.ViewObject, self.Obj2PropName, self.Obj1Value)
                    return True
                except Exception as e:
                    FreeCAD.Console.PrintError(f"DynamicData: error {e} setting {self.obj2.Label}.{self.Obj2PropName} to {self.Obj1Value}\n")
                    return False

        def bindRight(self):
            """bind to the property on the right"""
            #check for a type mismatch
            if self.Obj1Type != self.Obj2Type:
                FreeCAD.Console.PrintError(f"""
DynamicData error: Type mismatch.  {self.obj1.Label}.{self.Obj1PropName} is type {self.Obj1Type} where
{self.obj2.Label}.{self.Obj2PropName} is type {self.Obj2Type}""")
                return False
            # check for cyclic dependency
            # objects in obj.InList and obj.InListRecursive are dependent on obj
            # since this command binds a property of obj1 to obj2 we must check
            # to see if obj2 is in obj1's inlist
            if self.obj2 in self.obj1.InListRecursive:
                FreeCAD.Console.PrintError(f"""
DynamicData error: Cannot bind  {self.obj1.Label}.{self.Obj1PropName} to {self.obj2.Label}.{self.Obj2PropName}
because this would create a cyclic dependency.""")
                return False
            if self.Obj1IsView:
                FreeCAD.Console.PrintError(f"""
DynamicData error: {self.obj1.Label}.ViewObject.{self.Obj1PropName} is a view object expression,
which cannot be bound by expression.\n""")
                return False
            FreeCAD.Console.PrintMessage(f"""
DynamicData: binding {self.obj1.Label}.{self.Obj1PropName} to {self.obj2.Label}.{self.Obj2PropName}""")
            self.obj1.setExpression(self.Obj1PropName, f"{self.obj2.Name}.{self.Obj2PropName}")
            return True

        def bindLeft(self):
            """bind to the property selected on the left"""
            #check for a type mismatch
            if self.Obj2Type != self.Obj1Type:
                FreeCAD.Console.PrintError(f"""
DynamicData error: Type mismatch.  {self.obj2.Label}.{self.Obj2PropName} is type {self.Obj2Type} where
{self.obj1.Label}.{self.Obj1PropName} is type {self.Obj1Type}""")
                return False
            # check for cyclic dependency
            # objects in obj.InList and obj.InListRecursive are dependent on obj
            # since this command binds a property of obj2 to obj1 we must check
            # to see if obj1 is in obj2's inlist
            if self.obj1 in self.obj2.InListRecursive:
                FreeCAD.Console.PrintError(f"""
DynamicData error: Cannot bind  {self.obj2.Label}.{self.Obj2PropName} to {self.obj1.Label}.{self.Obj1PropName}
because this would create a cyclic dependency.""")
                return False
            if self.Obj2IsView:
                FreeCAD.Console.PrintError(f"""
DynamicData error: {self.obj2.Label}.ViewObject.{self.Obj2PropName} is a view object expression,
which cannot be bound by expression.\n""")
                return False
            FreeCAD.Console.PrintMessage(f"""
DynamicData: binding {self.obj2.Label}.{self.Obj2PropName} to {self.obj1.Label}.{self.Obj1PropName}""")
            self.obj2.setExpression(self.Obj2PropName, f"{self.obj1.Name}.{self.Obj1PropName}")
            return True

        def breakBindLeft(self):
            """Clears the expression binding the property on the left that is bound to the property on the right"""
            # check if the property on the left is already bound or not
            # if it's not bound by an expression, then the user might have selected the wrong
            # radio button by mistake, so alert to the error and return
            if not self.Obj1Expression:
                FreeCAD.Console.PrintError(f"""
DynamicData error: {self.obj1.Label}.{self.Obj1PropName} is not bound by an expression.\n""")
                return False
            if self.Obj2IsView:
                FreeCAD.Console.PrintError(f"""
DynamicData error: {self.obj2.Label}.ViewObject.{self.Obj2PropName} is a view object expression,
which cannot be bound by expression.\n""")
                return False
            self.obj1.setExpression(self.Obj1PropName, None)
            return True

        def breakBindRight(self):
            """Clears the expression binding the property on the right that is bound to the property on the left"""
            # check if the property on the right is already bound or not
            # if it's not bound by an expression, then the user might have selected the wrong
            # radio button by mistake, so alert to the error and return
            if not self.Obj2Expression:
                FreeCAD.Console.PrintError(f"""
DynamicData error: {self.obj2.Label}.{self.Obj2PropName} is not bound by an expression.\n""")
                return False
            #check if this is a view object property, which cannot be bound by expression
            if self.Obj2IsView:
                FreeCAD.Console.PrintError(f"""
DynamicData error: {self.obj2.Label}.ViewObject.{self.Obj2PropName} is a view object expression,
which cannot be bound by expression.\n""")
                return False
            self.obj2.setExpression(self.Obj2PropName, None)
            return True


        def fillUpList(self, obj, objList, idx):
            pg = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/DynamicData")
            supportViewObjectProperties = pg.GetBool('SupportViewObjectProperties', False)
            blacklist = ["ExpressionEngine","Proxy","Shape","DynamicData"]
            props = self.cmd.getAllProperties(obj, supportViewObjectProperties, blacklist)
            for prop in props:
                item = QtGui.QListWidgetItem(prop)
                objList.addItem(item)
                objList.setCurrentItem(item)
                if idx == 1:
                    tip = f"[{self.Obj1Type}]\nGroup: {self.Obj1Group}\nTooltip: {self.Obj1Tip}\nvalue: {self.Obj1Value}\nExpr: {self.Obj1Expression}"
                elif idx == 2:
                    tip = f"[{self.Obj2Type}]\nGroup: {self.Obj2Group}\nTooltip: {self.Obj2Tip}\nvalue: {self.Obj2Value}\nExpr: {self.Obj2Expression}"
                item.setToolTip(tip)
            if props:
                objList.setCurrentRow(0)

        def accept(self):
            func_map = {
                "copyLeftBtn" : self.copyLeft,
                "copyRightBtn" : self.copyRight,
                "setLeftBtn" : self.setLeft,
                "setRightBtn" : self.setRight,
                "bindLeftBtn" : self.bindLeft,
                "bindRightBtn" : self.bindRight,
                "breakBindLeftBtn" : self.breakBindLeft,
                "breakBindRightBtn" : self.breakBindRight,
            }
            radioBtn = self.btnGroup.checkedButton()
            if radioBtn:
                func = func_map.get(radioBtn.objectName())
                self.obj1.Document.openTransaction(f"DynamicData: {func.__name__}")
                retval = func()
                if retval == None: #user aborted
                    self.obj1.Document.abortTransaction()
                    return #doesn't close dialog
                elif retval == False: #error, but already reported in func(), so don't repeat it here
                    self.obj1.Document.abortTransaction()
                else:
                    self.obj1.Document.commitTransaction()
            self.pg.SetBool("UseExpression", self.byExpressionCheckBox.isChecked())
            super().accept()

        def reject(self):
            self.pg.SetBool("UseExpression", self.byExpressionCheckBox.isChecked())
            print("rejected")
            super().reject()

        def apply(self):
            self.applied = True
            self.accept()

        ### end of CopyDlg class definition

    def __init__(self):
        self.obj1 = None
        self.obj2 = None

    def GetResources(self):
        return {'Pixmap'  : os.path.join( iconPath , 'CopyProperty.svg'),
                'MenuText': "C&opy Property",
                'ToolTip' : "Copy/Set property values between selected objects"}


    def Activated(self):
        dlg = self.doDlg()
        while dlg.applied:
            dlg.deleteLater()
            dlg = self.doDlg()
        dlg.deleteLater()
        self.obj1.Document.recompute()

    def doDlg(self):
        dlg = DynamicDataCopyPropertyCommandClass.CopyDlg(self, self.obj1, self.obj2)
        dlg.exec_()
        return dlg

    def IsActive(self):
        self.obj1 = None
        self.obj2 = None
        selection = Gui.Selection.getSelection()
        if not selection:
            return False
        if len(selection) == 1:
            self.obj1 = selection[0]
            return True
        if len(selection) == 2:
            self.obj1 = selection[0]
            self.obj2 = selection[1]
            return True
        return False

class DynamicDataCommands:
    def GetCommands(self):

        return tuple(["DynamicDataCreateObject",
                     "DynamicDataToggleContainerClass",
                    "DynamicDataAddProperty",
                    "DynamicDataReferences",
                    "DynamicDataRemoveProperty",
                    "DynamicDataImportNamedConstraints",
                    "DynamicDataImportAliases",
                    "DynamicDataCopyProperty",
                    "DynamicDataRenameProperty",
                    "DynamicDataEditQuantityProperty",
                    "DynamicDataRetypeProperty",
                    "DynamicDataSetTooltip",
                    "DynamicDataMoveToNewGroup",
                    "DynamicDataEditEnumeration",
                    "DynamicDataCreateConfiguration",
                    "DynamicDataSettings",
                    ]) # a tuple of command names that you want to group

    def GetDefaultCommand(self): # return the index of the tuple of the default command. This method is optional and when not implemented '0' is used
        return 0

    def GetResources(self):
        return {'Pixmap'  : os.path.join( iconPath , 'CreateObject.svg'), 'MenuText': 'DynamicData Commands', 'ToolTip': 'DynamicData commands'}

    def IsActive(self): # optional
        return True





Gui.addCommand("DynamicDataCreateObject", DynamicDataCreateObjectCommandClass())
Gui.addCommand("DynamicDataToggleContainerClass", DynamicDataToggleContainerClassCommandClass())
Gui.addCommand("DynamicDataAddProperty", DynamicDataAddPropertyCommandClass())
Gui.addCommand("DynamicDataRemoveProperty", DynamicDataRemovePropertyCommandClass())
Gui.addCommand("DynamicDataReferences", DynamicDataReferencesCommandClass())
Gui.addCommand("DynamicDataMoveToNewGroup", DynamicDataMoveToNewGroupCommandClass())
Gui.addCommand("DynamicDataImportNamedConstraints", DynamicDataImportNamedConstraintsCommandClass())
Gui.addCommand("DynamicDataImportAliases", DynamicDataImportAliasesCommandClass())
Gui.addCommand("DynamicDataRenameProperty",DynamicDataRenamePropertyCommandClass())
Gui.addCommand("DynamicDataRetypeProperty", DynamicDataRetypePropertyCommandClass())
Gui.addCommand("DynamicDataEditQuantityProperty", DynamicDataEditQuantityPropertyCommandClass())
Gui.addCommand("DynamicDataSetTooltip", DynamicDataSetTooltipCommandClass())
Gui.addCommand("DynamicDataSettings", DynamicDataSettingsCommandClass())
Gui.addCommand("DynamicDataCopyProperty", DynamicDataCopyPropertyCommandClass())
Gui.addCommand("DynamicDataEditEnumeration",DynamicDataEditEnumerationCommandClass())
Gui.addCommand("DynamicDataCreateConfiguration", DynamicDataCreateConfigurationCommandClass())
Gui.addCommand("DynamicDataCommands", DynamicDataCommands())
